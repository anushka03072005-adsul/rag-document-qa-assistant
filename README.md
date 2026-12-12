# DocMind

**Ask questions about your PDFs and get answers that cite the exact page.**
A multi-user document Q&A app: upload PDFs into a shared workspace, ask in plain
language, and read a streamed answer whose every claim links back to its source
page. Retrieval quality is measured, not assumed: see [Evaluation](#evaluation).

FastAPI · PostgreSQL + pgvector · Celery + Redis · Sentence-Transformers · Groq LLM · React + TypeScript · Docker

**Live demo:** http://docmind-demo.indiasouthcentral.cloudapp.azure.com
(runs on a student-credit VM that is switched off at night, so it may be offline)

---

## Features

- **Workspaces and teams.** Sign up, create workspaces, invite members. Every
  query is scoped to one workspace, and outsiders get `404` for everything in it.
- **Background ingestion.** Uploads return immediately. A Celery worker parses the
  PDF page by page, chunks it, embeds it, and the UI shows *queued → processing → ready*.
- **Hybrid retrieval with reranking.** pgvector similarity search and Postgres
  full-text search are merged with Reciprocal Rank Fusion, then re-ordered by a
  cross-encoder.
- **Streamed answers with verified citations.** Tokens stream over Server-Sent
  Events. Each citation is checked against the pages actually retrieved: verified
  ones are clickable and show the source passage, and invented ones are flagged.
- **Follow-up questions.** "What about the second one?" is rewritten into a
  standalone question using the conversation history.
- **Evaluation dashboard.** An in-app page compares every retrieval configuration
  on the golden-set metrics.
- **Light and dark themes.** The theme follows the OS setting, can be toggled, and
  is applied before the first paint.
- **Production basics.** Rate limiting, request-id logging, tests, CI, and a public
  deployment on an Azure VM.

## Evaluation

A hand-written golden set of 47 questions over 4 public PDFs (44 answerable, 3
deliberately unanswerable), each labelled with the page that holds the answer.
The same questions are run through the original prototype (**baseline**) and DocMind.

| Metric (44 answerable questions) | Baseline (FAISS prototype) | DocMind (hybrid + rerank) |
|---|---|---|
| Hit@1: correct page ranked first | 47.7% | **72.7%** |
| Hit@5: correct page in the top 5 | 81.8% | **90.9%** |
| MRR@5 | 0.606 | **0.818** |
| Faithfulness (RAGAS): claims supported by the sources | 0.861 | **0.976** |
| Context recall (RAGAS): answer facts present in retrieved text | 0.682 | **0.830** |
| Answer relevancy (RAGAS) | 0.669 | 0.637 (about the same) |
| Wrongly says "not found" | 25.0% | **11.4%** |
| Correctly says "I don't know" (unanswerable) | 3/3 | 3/3 |

Ablation: plain vector search (pgvector) matches the baseline, and adding
keyword search with RRF alone doesn't help. **The cross-encoder reranker
produces the gain.** Its cost is latency: re-ranking 20 candidates takes about
3.7 s on a laptop CPU. The full results, per-document breakdown, latency and
analysis are in [`eval/RESULTS.md`](eval/RESULTS.md).

## Architecture

```mermaid
flowchart LR
    B[Browser<br/>React SPA] -->|HTTPS| W[nginx<br/>static files + /api proxy]
    W -->|REST + SSE| A[FastAPI]
    A -->|enqueue| R[(Redis)]
    R --> K[Celery worker<br/>parse · chunk · embed]
    K --> P[(Postgres<br/>+ pgvector)]
    A --> P
    A -->|rate-limit counters| R
    A -->|answer| G[Groq LLM]
```

**How a question is answered**

1. If there is history, the LLM rewrites the follow-up into a standalone question.
2. The question is embedded (MiniLM-L6), then searched two ways *inside the
   workspace only*: pgvector cosine search and Postgres full-text search, 20
   candidates each.
3. Reciprocal Rank Fusion merges the two lists using only ranks, so their
   incomparable scores never need normalising.
4. A cross-encoder reads each (question, passage) pair and re-orders them. The top 5 go to the LLM.
5. The LLM must cite `[file.pdf, p. N]` after each fact. The answer streams to
   the browser token by token.
6. Citations are matched against the retrieved pages. The answer, citations and
   latency are saved to the conversation.

## Run it locally

You need Docker and a free [Groq API key](https://console.groq.com).

```bash
cp .env.example .env        # set GROQ_API_KEY and JWT_SECRET
docker compose up -d --build
```

Open <http://localhost:8080>. API docs are at <http://localhost:8000/docs>.

<details>
<summary>Development mode (hot reload)</summary>

```bash
docker compose up -d postgres redis
cd backend
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload                        # API on :8000
celery -A app.worker.celery_app worker --pool=solo   # in another terminal

cd ../frontend
npm ci && npm run dev                                # UI on :5173, proxies /api to :8000
```
</details>

## Tests and CI

```bash
cd backend && pytest
```

The tests run against a separate `*_test` database, with fake embeddings
and a stubbed LLM, so they need no model downloads and no API key. They cover
workspace isolation (every route), retrieval staying inside its workspace in all
three modes, upload validation, citation verification, the streamed chat turn,
rate limits and error handling. GitHub Actions runs lint and tests against real
Postgres + pgvector and Redis, and type-checks and builds the frontend
([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## Deployment

The live demo runs the same `docker compose` stack on one small **Azure VM**
(Ubuntu 24.04, 2 vCPU, 4 GB RAM + 4 GB swap):

```bash
git clone https://github.com/anushka03072005-adsul/rag-document-qa-assistant.git docmind
cd docmind && cp .env.example .env
# in .env: GROQ_API_KEY, a new JWT_SECRET and POSTGRES_PASSWORD,
#          WEB_BIND=0.0.0.0 and WEB_HOST_PORT=80 to publish the site
docker compose up -d --build
```

- Only port 80 (nginx) is public. The API, Postgres and Redis stay bound to the VM itself.
- A systemd unit runs `docker compose up -d` at boot, so the app comes back after a restart.
  To save credit, a cron job stops (deallocates) the VM every night. It uses the
  VM's managed identity, whose permissions cover only that one VM.
- On Azure, Docker's default MTU (1500) made HTTPS downloads from inside containers
  hang. Setting MTU 1400 for the Docker daemon and the compose network fixed it.
- Secrets exist only in the server's `.env` (mode 600), never in the repository.
- `deploy/huggingface/` holds an alternative single-container image (nginx, API,
  worker and Redis under supervisord) for a Hugging Face Docker Space with an
  external Postgres such as Neon.

## Design decisions

| Decision | Why |
|---|---|
| **pgvector instead of FAISS files** | Vectors live next to the rows they belong to, so the workspace filter, deletes (cascade) and backups are all ordinary SQL. There's no separate index file to keep in sync. |
| **Hybrid search + RRF** | Embeddings miss exact terms (names, acronyms, numbers), and keyword search misses paraphrases. RRF merges them without score calibration. |
| **Cross-encoder rerank on 20 candidates** | Much more precise than comparing embeddings, but too slow for the whole workspace, so it only re-orders the shortlist. This is where the measured gain comes from. |
| **Chunks split per page** | Every chunk keeps an exact page number, which citations depend on. |
| **Citations verified server-side** | The UI never links a page that wasn't retrieved, and invented citations are visible instead of silently trusted. |
| **`404` instead of `403` for other workspaces** | It doesn't reveal that a workspace or document exists. |
| **Celery for ingestion** | Parsing and embedding a large PDF takes seconds to minutes. The upload request returns `202` at once, and a crashed worker's task is redelivered (`acks_late`). |
| **Redis rate limits that fail open** | Limits protect the free LLM quota and slow password guessing. If Redis is down, users aren't locked out. |
| **Same model as the prototype (Groq `gpt-oss-20b`)** | The evaluation compares retrieval, not LLMs. |

**Known trade-offs:**
- Access tokens are kept in `localStorage`, which is simple but readable by XSS. An httpOnly-cookie refresh flow would be the next step.
- Scanned PDFs need OCR, which isn't supported.
- The free Groq tier limits daily usage.

## Project structure

```
backend/     FastAPI app (routers → services → models), Celery worker, Alembic migrations, tests
frontend/    React + Vite + TypeScript + Tailwind single-page app, nginx config
eval/        golden set, evaluation runner, RAGAS judge, report → eval/RESULTS.md
deploy/      alternative single-container image (Hugging Face Space)
legacy/      the original FAISS prototype, kept unchanged as the evaluation baseline
```
