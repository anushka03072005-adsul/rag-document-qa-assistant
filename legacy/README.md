# Legacy system (pre-DocMind)

The original FAISS + Groq RAG prototype, kept unchanged so the Phase 0 baseline
(`eval/run_baseline.py`) stays reproducible. Not used by the new backend.

Run it from this folder (it reads `data/` and writes `faiss_store/` relative to the current directory):

```bash
cd legacy
mkdir data            # put your PDFs here
uvicorn web_app:app --reload   # or: python app.py
```
