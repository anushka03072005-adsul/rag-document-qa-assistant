"""Score saved answers with RAGAS (faithfulness, answer relevancy, context recall).

Reads eval/results/<config>.json (written by run_baseline.py / run_eval.py) and
writes eval/results/ragas_<config>.json. Nothing is regenerated: the judge only
grades the answers and contexts that were saved, so every config is judged on
exactly what its LLM saw and said.

Judge models (Groq free tier: 1,000 requests/day and 8K tokens/min per model):
  * faithfulness + context recall -> openai/gpt-oss-120b (stronger model than the generator)
  * answer relevancy              -> openai/gpt-oss-20b   (it only writes a question back from
    the answer, then compares embeddings; runs on a separate quota)
Embeddings for answer relevancy: local all-MiniLM-L6-v2 (same model as retrieval).

Progress is saved after every question; re-running skips questions already scored.
Only answerable questions are scored (unanswerable ones have no reference answer).

Usage:  python eval/ragas_judge.py baseline hybrid_rerank [--limit N]

Scope: full RAGAS runs on the baseline and the shipped config (hybrid_rerank).
The vector / hybrid ablations are compared by retrieval metrics only, because
the Groq free tier allows 200K tokens per model per day (see RESULTS.md).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")  # no usage telemetry

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "eval" / "results"
sys.path.insert(0, str(ROOT / "backend"))

from openai import AsyncOpenAI  # noqa: E402
from ragas.embeddings import HuggingFaceEmbeddings  # noqa: E402
from ragas.llms import llm_factory  # noqa: E402
from ragas.metrics.collections import AnswerRelevancy, ContextRecall, Faithfulness  # noqa: E402

from app.core.config import get_settings  # noqa: E402

GROQ_BASE_URL = "https://api.groq.com/openai/v1"  # Groq's OpenAI-compatible endpoint
STRONG_JUDGE = "openai/gpt-oss-120b"
LIGHT_JUDGE = "openai/gpt-oss-20b"
METRICS = ("faithfulness", "answer_relevancy", "context_recall")
MAX_LIMIT_WAITS = 60  # per metric call; daily-token windows can take hours to refill
_RETRY_IN = re.compile(r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?")


def rate_limit_wait(err: Exception) -> float | None:
    """Seconds Groq asks us to wait, if this is a 429; else None."""
    text = str(err)
    if "429" not in text and "Rate limit" not in text:
        return None
    m = _RETRY_IN.search(text)
    if not m or not any(m.groups()):
        return 60.0
    h, mins, sec = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mins * 60 + sec + 5


def build_metrics() -> dict[str, Any]:
    # The OpenAI SDK retries 429s itself, honouring Groq's retry-after header.
    client = AsyncOpenAI(api_key=get_settings().groq_api_key, base_url=GROQ_BASE_URL, max_retries=12)
    judge_args = {"temperature": 0.0, "max_tokens": 4096, "reasoning_effort": "low"}
    strong = llm_factory(STRONG_JUDGE, client=client, **judge_args)
    light = llm_factory(LIGHT_JUDGE, client=client, **judge_args)
    emb = HuggingFaceEmbeddings(model=f"sentence-transformers/{get_settings().embedding_model}", device="cpu")
    return {
        "faithfulness": Faithfulness(llm=strong),
        "answer_relevancy": AnswerRelevancy(llm=light, embeddings=emb),
        "context_recall": ContextRecall(llm=strong),
    }


async def score_item(metrics: dict[str, Any], rec: dict[str, Any], prev: dict[str, Any] | None) -> dict[str, Any]:
    """Score one answer. Metrics that already succeeded for this exact answer are kept."""
    same_answer = bool(prev) and prev.get("answer") == rec["answer"]
    out: dict[str, Any] = {}
    calls = {
        "faithfulness": lambda m: m.ascore(user_input=rec["question"], response=rec["answer"], retrieved_contexts=rec["contexts"]),
        "answer_relevancy": lambda m: m.ascore(user_input=rec["question"], response=rec["answer"]),
        "context_recall": lambda m: m.ascore(user_input=rec["question"], retrieved_contexts=rec["contexts"], reference=rec["ground_truth"]),
    }
    for name in METRICS:
        if same_answer and name not in prev.get("errors", {}):
            out[name] = prev.get(name)
            continue
        for _ in range(MAX_LIMIT_WAITS):
            try:
                value = float((await calls[name](metrics[name])).value)
                out[name] = None if math.isnan(value) else round(value, 4)
                break
            except Exception as e:  # one failed metric must not lose the others
                wait = rate_limit_wait(e)
                if wait is not None:
                    print(f"    {name}: Groq rate limit, waiting {wait / 60:.1f} min", flush=True)
                    await asyncio.sleep(wait)
                    continue
                out[name] = None
                out.setdefault("errors", {})[name] = f"{type(e).__name__}: {str(e)[:300]}"
                break
        else:
            out[name] = None
            out.setdefault("errors", {})[name] = "gave up after repeated rate limits"
    return out


async def judge(config: str, metrics: dict[str, Any], limit: int | None, pause: float) -> None:
    src = RESULTS_DIR / f"{config}.json"
    if not src.exists():
        print(f"[{config}] skipped: {src.name} not found")
        return
    run = json.loads(src.read_text(encoding="utf-8"))
    if run.get("partial"):
        print(f"[{config}] skipped: answers are still being generated (partial run)")
        return
    out_path = RESULTS_DIR / f"ragas_{config}.json"
    saved = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    scores: dict[str, Any] = saved.get("scores", {})

    todo = [r for r in run["items"] if r["answerable"] and r.get("answer")][:limit]
    for n, rec in enumerate(todo, start=1):
        prev = scores.get(rec["id"])
        if prev and not prev.get("errors") and prev.get("answer") == rec["answer"]:
            continue  # already scored this exact answer
        t0 = time.perf_counter()
        result = await score_item(metrics, rec, prev)
        result["answer"] = rec["answer"]  # lets a re-run detect regenerated answers
        scores[rec["id"]] = result
        shown = " ".join(f"{k}={result[k]}" for k in METRICS)
        print(f"[{config}] {n}/{len(todo)} {rec['id']}: {shown} ({time.perf_counter() - t0:.0f}s)"
              + (f" ERR {list(result['errors'])}" if result.get("errors") else ""), flush=True)
        out_path.write_text(json.dumps({
            "config": config,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "judges": {"faithfulness": STRONG_JUDGE, "context_recall": STRONG_JUDGE,
                       "answer_relevancy": f"{LIGHT_JUDGE} + {get_settings().embedding_model}"},
            "scores": scores,
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        await asyncio.sleep(pause)  # spread load under the tokens-per-minute limit


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("configs", nargs="+", help="baseline / vector / hybrid / hybrid_rerank")
    ap.add_argument("--limit", type=int, default=None, help="only the first N answerable questions")
    ap.add_argument("--pause", type=float, default=20.0, help="seconds between questions")
    args = ap.parse_args()
    metrics = build_metrics()
    for config in args.configs:
        await judge(config, metrics, args.limit, args.pause)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
