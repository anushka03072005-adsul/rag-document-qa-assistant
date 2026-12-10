"""Run the golden set through the NEW DocMind pipeline for one or more retrieval modes.

For each mode this records, per question: the top-5 retrieved chunks and the
rank of the first correct (document, page), the answer generated from those
chunks by the same prompt/model the API uses, and timings. Output files have
the same shape as results/baseline.json so every config is scored the same way
(Hit@k / MRR here, RAGAS in ragas_judge.py, tables in report.py).

The eval corpus (eval/data/*.pdf) is ingested once into a dedicated workspace
through the real ingestion code, and reused on later runs.

Usage (from the repo root, with docker-compose postgres running):
    python eval/run_eval.py --modes vector hybrid hybrid_rerank
    python eval/run_eval.py --modes hybrid --retrieval-only     # no LLM calls
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from groq import Groq, RateLimitError  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import Document, DocumentStatus, User, Workspace, WorkspaceMember, WorkspaceRole  # noqa: E402
from app.services import llm, storage  # noqa: E402
from app.services.ingestion import ingest_document  # noqa: E402
from app.services.retrieval import RetrievalMode, retrieve  # noqa: E402
from common import ABSTAIN_RE  # noqa: E402  (same abstention heuristic for every config)

DATA_DIR = ROOT / "eval" / "data"
RESULTS_DIR = ROOT / "eval" / "results"
GOLDEN_PATH = ROOT / "eval" / "golden_set.json"
EVAL_EMAIL = "eval-runner@docmind.local"
EVAL_WORKSPACE = "eval-corpus"
RETRIEVAL_K = 5


# ---------------------------------------------------------------- corpus


def ensure_corpus(golden: dict[str, Any]) -> Workspace:
    """Get (or build) the eval workspace containing exactly the golden-set documents."""
    wanted = sorted(golden["documents"])
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == EVAL_EMAIL))
        if user is None:
            # Not a login account: the hash is not a bcrypt hash, so no password matches.
            user = User(email=EVAL_EMAIL, password_hash="!disabled")
            db.add(user)
            db.flush()
        ws = db.scalar(select(Workspace).where(Workspace.owner_id == user.id, Workspace.name == EVAL_WORKSPACE))
        if ws is None:
            ws = Workspace(name=EVAL_WORKSPACE, owner_id=user.id)
            ws.members.append(WorkspaceMember(user_id=user.id, role=WorkspaceRole.owner))
            db.add(ws)
        db.commit()

        docs = {d.filename: d for d in db.scalars(select(Document).where(Document.workspace_id == ws.id))}
        for name in wanted:
            doc = docs.get(name)
            if doc is not None and doc.status == DocumentStatus.ready:
                continue
            src = DATA_DIR / name
            if not src.exists():
                raise SystemExit(f"missing {src}; run: python eval/data/download.py")
            if doc is None:
                doc = Document(workspace_id=ws.id, filename=name, storage_path="", size_bytes=0, uploaded_by=user.id)
                db.add(doc)
                db.flush()
                path = storage.document_path(ws.id, doc.id)
                with src.open("rb") as f:
                    doc.size_bytes = storage.save_pdf(f, path)
                doc.storage_path = str(path)
                db.commit()
            print(f"[corpus] ingesting {name} ...", flush=True)
            ingest_document(db, doc.id)  # same code the Celery worker runs
            db.refresh(doc)
            if doc.status != DocumentStatus.ready:
                raise SystemExit(f"ingestion failed for {name}: {doc.error}")
        db.refresh(ws)
        return ws


# ---------------------------------------------------------------- generation


class Answerer:
    """Streams an answer exactly like the API (same messages and model args), but
    retries rate-limit errors itself so that only the successful attempt is timed."""

    def __init__(self) -> None:
        self.client = Groq(api_key=get_settings().groq_api_key, max_retries=0)

    def answer(self, question: str, sources: list[Any]) -> tuple[str, float, float | None, int]:
        attempts = 0
        while True:
            attempts += 1
            try:
                t0 = time.perf_counter()
                first: float | None = None
                parts: list[str] = []
                stream = self.client.chat.completions.create(
                    messages=llm.build_answer_messages(question, sources),  # type: ignore[arg-type]
                    stream=True,
                    **llm._completion_args(),
                )
                for chunk in stream:
                    if chunk.choices and chunk.choices[0].delta.content:
                        first = first if first is not None else time.perf_counter() - t0
                        parts.append(chunk.choices[0].delta.content.translate(llm._SPACE_FIX))
                return "".join(parts).strip(), (time.perf_counter() - t0) * 1000, (first or 0) * 1000, attempts
            except RateLimitError as e:
                wait = _retry_after(e)
                print(f"    rate limited; waiting {wait:.0f}s", flush=True)
                time.sleep(wait)


def _retry_after(e: RateLimitError) -> float:
    try:
        return max(1.0, float(e.response.headers.get("retry-after", "10"))) + 1
    except (TypeError, ValueError):
        return 15.0


# ---------------------------------------------------------------- main


def run_mode(ws: Workspace, golden: dict[str, Any], mode: RetrievalMode, retrieval_only: bool, pause: float) -> Path:
    out_path = RESULTS_DIR / f"{mode.value}.json"
    previous = _load_previous(out_path) if not retrieval_only else {}
    answerer = None if retrieval_only else Answerer()
    settings = get_settings()
    records = []
    items = golden["items"]
    for n, item in enumerate(items, start=1):
        q = item["question"]
        with SessionLocal() as db:
            t0 = time.perf_counter()
            chunks = retrieve(db, ws.id, q, mode, top_k=RETRIEVAL_K)
            retrieval_ms = (time.perf_counter() - t0) * 1000
        retrieved = [{"source": c.filename, "page": c.page_number, "score": round(c.score, 4)} for c in chunks]
        rank = None
        if item["answerable"]:
            rank = next(
                (i for i, r in enumerate(retrieved, 1) if r["source"] == item["document"] and r["page"] in item["pages"]),
                None,
            )
        rec: dict[str, Any] = {
            "id": item["id"],
            "question": q,
            "ground_truth": item["ground_truth"],
            "document": item["document"],
            "pages": item["pages"],
            "answerable": item["answerable"],
            "retrieved": retrieved,
            "first_hit_rank": rank,
            "contexts": [c.content for c in chunks],
            "retrieval_ms": round(retrieval_ms, 1),
            "answer": None,
            "error": None,
        }
        prev = previous.get(item["id"])
        if answerer is None:
            rec["error"] = "skipped: --retrieval-only"
        elif prev and prev.get("answer") and prev.get("contexts") == rec["contexts"]:
            # Resume: same retrieval as last run, keep its answer/timings.
            rec.update({k: prev[k] for k in ("answer", "generation_ms", "first_token_ms", "latency_ms", "attempts")})
        else:
            answer, gen_ms, first_ms, attempts = answerer.answer(q, chunks)
            rec.update(
                answer=answer,
                generation_ms=round(gen_ms, 1),
                first_token_ms=round(first_ms, 1),
                latency_ms=round(retrieval_ms + gen_ms, 1),
                attempts=attempts,
            )
            time.sleep(pause)  # stay under the tokens-per-minute limit instead of hitting it
        if rec["answer"] is not None:
            rec["abstained"] = bool(ABSTAIN_RE.search(rec["answer"]))
            cits, unverified = llm.extract_citations(rec["answer"], chunks)
            rec["citations"] = [{"source": c.filename, "page": c.page_number} for c in cits]
            rec["unverified_citations"] = unverified
        records.append(rec)
        print(f"[{mode.value}] {n}/{len(items)} {item['id']}: rank={rank} retrieval={retrieval_ms:.0f}ms"
              + (f" latency={rec.get('latency_ms', 0):.0f}ms" if rec["answer"] else ""), flush=True)
        _save(out_path, mode, settings, golden, records, partial=n < len(items))
    return out_path


def _save(path: Path, mode: RetrievalMode, settings: Any, golden: dict, records: list, partial: bool) -> None:
    out = {
        "system": f"docmind ({mode.value})",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "partial": partial,
        "golden_set_version": golden.get("version"),
        "config": {
            "retrieval_mode": mode.value,
            "top_k": RETRIEVAL_K,
            "candidates": settings.retrieval_candidates,
            "rrf_k": settings.rrf_k,
            "embedding_model": settings.embedding_model,
            "reranker_model": settings.reranker_model if mode is RetrievalMode.hybrid_rerank else None,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "llm": settings.llm_model,
            "llm_reasoning_effort": settings.llm_reasoning_effort,
            "note": "latency_ms = retrieval (embed + search + fusion/rerank) + streamed generation; "
            "rate-limit waits excluded; measured on a local laptop CPU",
        },
        "summary": summarize(records),
        "items": records,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Same metric definitions as run_baseline.py."""
    ans = [r for r in records if r["answerable"]]
    neg = [r for r in records if not r["answerable"]]

    def hit_at(k: int) -> float:
        return round(sum(1 for r in ans if r["first_hit_rank"] and r["first_hit_rank"] <= k) / len(ans), 3) if ans else 0.0

    def rate(rs: list[dict[str, Any]]) -> float | None:
        done = [r for r in rs if r.get("answer") is not None]
        return round(sum(r["abstained"] for r in done) / len(done), 3) if done else None

    lat = [r["latency_ms"] for r in records if r.get("latency_ms") is not None]
    ret = [r["retrieval_ms"] for r in records]
    return {
        "n_items": len(records),
        "retrieval": {
            "hit@1": hit_at(1),
            "hit@3": hit_at(3),
            "hit@5": hit_at(5),
            "mrr@5": round(sum(1 / r["first_hit_rank"] for r in ans if r["first_hit_rank"]) / len(ans), 3) if ans else 0.0,
        },
        "abstention_heuristic": {
            "correct_abstain_rate_on_unanswerable": rate(neg),
            "false_abstain_rate_on_answerable": rate(ans),
        },
        "latency_ms": {
            "mean": round(statistics.mean(lat), 1) if lat else None,
            "p50": round(statistics.median(lat), 1) if lat else None,
            "p95": round(sorted(lat)[min(len(lat) - 1, round(0.95 * (len(lat) - 1)))], 1) if lat else None,
            "retrieval_p50": round(statistics.median(ret), 1) if ret else None,
        },
    }


def _load_previous(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    return {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["items"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", default=[m.value for m in RetrievalMode], choices=[m.value for m in RetrievalMode])
    ap.add_argument("--retrieval-only", action="store_true", help="skip answer generation (no LLM calls)")
    ap.add_argument("--pause", type=float, default=12.0, help="seconds between LLM calls (8K tokens/min free tier)")
    args = ap.parse_args()

    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    ws = ensure_corpus(golden)
    for mode in args.modes:
        path = run_mode(ws, golden, RetrievalMode(mode), args.retrieval_only, args.pause)
        print(json.dumps(json.loads(path.read_text(encoding="utf-8"))["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
