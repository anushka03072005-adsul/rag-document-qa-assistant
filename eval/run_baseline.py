"""Run the ORIGINAL (legacy) RAG system against the golden set.

What is measured
----------------
* Retrieval: Hit@1/3/5 and MRR@5 -- did a chunk from the correct document AND
  page come back? (answerable items only)
* Answers: the legacy `RAGSearch.search_and_summarize(query, top_k=3)` output,
  exactly as the old web app called it, plus end-to-end latency.
* Abstention (heuristic): does it decline on unanswerable questions, and how
  often does it wrongly decline on answerable ones?

Answers and contexts are saved so Phase 4 can score this same run with RAGAS.

Faithfulness to the old system
------------------------------
The legacy code is imported unchanged from legacy/src. The only difference is
that the legacy `FaissVectorStore.build_from_documents` throws away each
chunk's source/page metadata, which makes Hit@k impossible to compute. So this
script performs the same steps itself (same loader, same splitter settings,
same embedding model, same FAISS IndexFlatL2) but keeps `source` and `page`
next to the `text` in the metadata. Retrieval results are therefore identical
to the legacy system's; we can just see where they came from.

Usage:  python eval/run_baseline.py [--limit N]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "eval"
DATA_DIR = EVAL_DIR / "data"
RESULTS_DIR = EVAL_DIR / "results"
INDEX_DIR = RESULTS_DIR / ".baseline_index"
GOLDEN_PATH = EVAL_DIR / "golden_set.json"

sys.path.insert(0, str(ROOT / "legacy"))

from src.data_loader import load_all_documents  # noqa: E402
from src.embedding import EmbeddingPipeline  # noqa: E402
from src.search import RAGSearch  # noqa: E402
from src.vectorstore import FaissVectorStore  # noqa: E402

RETRIEVAL_K = 5  # for Hit@k / MRR
ANSWER_TOP_K = 3  # what the legacy web app passed to search_and_summarize

# Phrases the legacy prompt tends to produce when it declines.
ABSTAIN_RE = re.compile(
    r"not (?:be )?(?:found|present|available|mentioned|provided|contain|stated|specified|included)"
    r"|(?:doesn't|does not|do not|don't) (?:contain|mention|provide|include|specify|state)"
    r"|(?:i )?(?:don't|do not) know|no (?:relevant )?information|cannot (?:be )?(?:determined|answer)"
    r"|no relevant documents",
    re.IGNORECASE,
)


def build_index() -> int:
    """Index eval/data with the legacy pipeline, keeping source+page metadata."""
    if INDEX_DIR.exists():
        shutil.rmtree(INDEX_DIR)
    docs = load_all_documents(str(DATA_DIR))
    pipe = EmbeddingPipeline()  # legacy defaults: all-MiniLM-L6-v2, 1000/200
    chunks = pipe.chunk_documents(docs)
    embeddings = np.asarray(pipe.embed_chunks(chunks), dtype="float32")
    metadatas = [
        {
            "text": c.page_content,
            "source": Path(c.metadata["source"]).name,
            "page": int(c.metadata["page"]) + 1,  # PyPDFLoader is 0-indexed
        }
        for c in chunks
    ]
    store = FaissVectorStore(persist_dir=str(INDEX_DIR))
    store.add_embeddings(embeddings, metadatas)
    store.save()
    return len(chunks)


def first_hit_rank(retrieved: list[dict[str, Any]], document: str, pages: list[int]) -> int | None:
    for rank, r in enumerate(retrieved, start=1):
        if r["source"] == document and r["page"] in pages:
            return rank
    return None


def is_auth_error(e: Exception) -> bool:
    return "AuthenticationError" in type(e).__name__ or "401" in str(e)


def answer_with_retry(rag: RAGSearch, question: str, attempts: int = 4) -> tuple[str | None, str | None]:
    delay = 5.0
    for i in range(attempts):
        try:
            return rag.search_and_summarize(question, top_k=ANSWER_TOP_K), None
        except Exception as e:  # rate limits / transient network errors
            if i == attempts - 1 or is_auth_error(e):
                return None, f"{type(e).__name__}: {e}"
            time.sleep(delay)
            delay *= 2
    return None, "unreachable"


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="only run the first N items")
    ap.add_argument("--retrieval-only", action="store_true", help="skip the LLM; compute retrieval metrics only")
    args = ap.parse_args()

    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    items = golden["items"][: args.limit]

    n_chunks = build_index()
    rag = RAGSearch(persist_dir=str(INDEX_DIR))  # legacy class, loads our index
    llm_model = getattr(rag.llm, "model_name", None) or getattr(rag.llm, "model", None)

    records: list[dict[str, Any]] = []
    llm_disabled: str | None = "skipped: --retrieval-only" if args.retrieval_only else None
    for n, item in enumerate(items, start=1):
        q = item["question"]
        print(f"\n[{n}/{len(items)}] {item['id']}: {q}")

        hits = rag.vectorstore.query(q, top_k=RETRIEVAL_K)
        retrieved = [
            {"source": h["metadata"]["source"], "page": h["metadata"]["page"], "distance": float(h["distance"])}
            for h in hits
        ]
        contexts = [h["metadata"]["text"] for h in hits[:ANSWER_TOP_K]]

        t0 = time.perf_counter()
        if llm_disabled:
            answer, error = None, llm_disabled
        else:
            answer, error = answer_with_retry(rag, q)
            if error and "401" in error:
                llm_disabled = "skipped: LLM authentication failed (check GROQ_API_KEY)"
        latency_ms = (time.perf_counter() - t0) * 1000

        rank = first_hit_rank(retrieved, item["document"], item["pages"]) if item["answerable"] else None
        records.append(
            {
                "id": item["id"],
                "question": q,
                "ground_truth": item["ground_truth"],
                "document": item["document"],
                "pages": item["pages"],
                "answerable": item["answerable"],
                "retrieved": retrieved,
                "first_hit_rank": rank,
                "contexts": contexts,
                "answer": answer,
                "abstained": bool(answer and ABSTAIN_RE.search(answer)),
                "latency_ms": round(latency_ms, 1),
                "error": error,
            }
        )
        print(f"    hit_rank={rank}  latency={latency_ms:.0f}ms  error={error}")

    ans = [r for r in records if r["answerable"]]
    neg = [r for r in records if not r["answerable"]]
    ok = [r for r in records if r["error"] is None]

    def hit_at(k: int, rs: list[dict[str, Any]]) -> float:
        return sum(1 for r in rs if r["first_hit_rank"] and r["first_hit_rank"] <= k) / len(rs) if rs else 0.0

    def mrr(rs: list[dict[str, Any]]) -> float:
        return sum(1 / r["first_hit_rank"] for r in rs if r["first_hit_rank"]) / len(rs) if rs else 0.0

    def rate(rs: list[dict[str, Any]]) -> float | None:
        """Share of answered items that abstained; None if nothing was answered."""
        answered = [r for r in rs if r["answer"] is not None]
        return round(sum(r["abstained"] for r in answered) / len(answered), 3) if answered else None

    per_doc = {}
    for doc in sorted({r["document"] for r in ans}):
        rs = [r for r in ans if r["document"] == doc]
        per_doc[doc] = {"n": len(rs), "hit@5": round(hit_at(5, rs), 3), "mrr@5": round(mrr(rs), 3)}

    latencies = [r["latency_ms"] for r in ok]
    summary = {
        "n_items": len(records),
        "n_answerable": len(ans),
        "n_unanswerable": len(neg),
        "n_errors": len(records) - len(ok),
        "retrieval": {
            "hit@1": round(hit_at(1, ans), 3),
            "hit@3": round(hit_at(3, ans), 3),
            "hit@5": round(hit_at(5, ans), 3),
            "mrr@5": round(mrr(ans), 3),
            "per_document": per_doc,
        },
        "abstention_heuristic": {
            "correct_abstain_rate_on_unanswerable": rate(neg),
            "false_abstain_rate_on_answerable": rate(ans),
        },
        "latency_ms": {
            "mean": round(statistics.mean(latencies), 1) if latencies else None,
            "p50": round(pct(latencies, 0.5), 1) if latencies else None,
            "p95": round(pct(latencies, 0.95), 1) if latencies else None,
        },
    }

    out = {
        "system": "baseline (legacy FAISS + Groq)",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "golden_set_version": golden.get("version"),
        "config": {
            "loader": "langchain PyPDFLoader (1 doc per page)",
            "chunker": "RecursiveCharacterTextSplitter chunk_size=1000 overlap=200",
            "embedding_model": "all-MiniLM-L6-v2",
            "index": "faiss IndexFlatL2",
            "n_chunks": n_chunks,
            "retrieval_k_for_metrics": RETRIEVAL_K,
            "answer_top_k": ANSWER_TOP_K,
            "llm": llm_model,
            "note": "latency_ms = end-to-end search_and_summarize (embed query + FAISS + Groq), measured on a local laptop",
        },
        "summary": summary,
        "items": records,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / "baseline.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n" + json.dumps(summary, indent=2))
    print(f"\nSaved {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
