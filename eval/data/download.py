"""Download the public evaluation PDFs into eval/data/.

civicsphere_ai.pdf is committed to the repo. The others are fetched from their
official sources (arXiv papers are not redistributed here because of licensing).

Usage:  python eval/data/download.py
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent

SOURCES: dict[str, str] = {
    # NIST AI Risk Management Framework 1.0 (US Government work, public domain)
    "nist_ai_rmf.pdf": "https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf",
    # Lewis et al. 2020, "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks"
    "rag_paper.pdf": "https://arxiv.org/pdf/2005.11401v4",
    # Reimers & Gurevych 2019, "Sentence-BERT"
    "sbert_paper.pdf": "https://arxiv.org/pdf/1908.10084v1",
}


def download(name: str, url: str) -> None:
    target = DATA_DIR / name
    if target.exists():
        print(f"[skip] {name} already exists")
        return
    print(f"[get ] {name} <- {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "docmind-eval/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    if not data.startswith(b"%PDF"):
        raise RuntimeError(f"{url} did not return a PDF")
    target.write_bytes(data)


def main() -> int:
    for name, url in SOURCES.items():
        download(name, url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
