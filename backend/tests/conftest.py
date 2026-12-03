"""Test setup.

- A separate database (`<name>_test`), created and migrated with Alembic once
  per run, emptied after every test. The real database is never touched.
- Redis database 15, flushed after every test (for the rate limiter).
- Fake embeddings and reranker (word hashing instead of neural models), so
  tests are fast, need no model downloads, and still rank sensibly.
- Celery runs tasks inline ("eager"), so an upload is processed before the
  upload request returns.
- No Groq key: tests that need answers patch `llm.stream_answer`.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path

# ---- environment, before any app module reads settings -------------------
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 32)
os.environ["GROQ_API_KEY"] = ""
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="docmind-test-uploads-")
# High limits by default; test_platform.py lowers them where it checks them.
for _name in ("AUTH_PER_MINUTE", "QUESTIONS_PER_MINUTE", "UPLOADS_PER_HOUR"):
    os.environ[f"RATE_LIMIT_{_name}"] = "1000"

from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import get_settings  # noqa: E402

_base = get_settings()
_db_url = make_url(os.environ.get("TEST_DATABASE_URL") or _base.database_url)
if not (_db_url.database or "").endswith("_test"):
    _db_url = _db_url.set(database=f"{_db_url.database}_test")
os.environ["DATABASE_URL"] = _db_url.render_as_string(hide_password=False)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL") or re.sub(r"/\d+$", "", _base.redis_url) + "/15"
get_settings.cache_clear()

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from redis import Redis  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
DIM = get_settings().embedding_dim


def _ensure_database() -> None:
    url = make_url(get_settings().database_url)
    assert url.database and url.database.endswith("_test"), "refusing to run tests on a non-test database"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}):
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")


# ---- fakes for the ML models ----------------------------------------------

_WORD = re.compile(r"[a-z0-9]+")


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Bag of hashed words, L2-normalised: texts sharing words are 'similar'."""
    out = []
    for t in texts:
        v = [0.0] * DIM
        for w in _WORD.findall(t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in v))
        out.append([x / norm for x in v] if norm else [1.0] + [0.0] * (DIM - 1))
    return out


class FakeReranker:
    """Scores (query, passage) by how many query words the passage contains."""

    def predict(self, pairs: list[tuple[str, str]], show_progress_bar: bool = False) -> list[float]:
        return [float(len(set(_WORD.findall(q.lower())) & set(_WORD.findall(p.lower())))) for q, p in pairs]


# ---- session-wide setup -----------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    _ensure_database()
    yield
    from app.db.session import engine

    engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _eager_celery() -> None:
    from app.worker.celery_app import celery_app

    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = True


@pytest.fixture(autouse=True)
def _fake_models(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import ingestion, retrieval

    monkeypatch.setattr(ingestion, "embed_texts", fake_embed)
    monkeypatch.setattr(retrieval, "embed_texts", fake_embed)
    monkeypatch.setattr(retrieval, "get_reranker", lambda: FakeReranker())


@pytest.fixture(autouse=True)
def _clean_state() -> Iterator[None]:
    yield
    from app.db.base import Base
    from app.db.session import engine

    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    Redis.from_url(get_settings().redis_url).flushdb()  # db 15 only


# ---- helpers ------------------------------------------------------------------


@pytest.fixture
def client() -> TestClient:
    from app.main import app

    # Not used as a context manager, so the startup model warm-up never runs.
    return TestClient(app)


class Api:
    """Small helper so tests read as user actions."""

    def __init__(self, client: TestClient) -> None:
        self.c = client
        self._n = 0

    def user(self, email: str | None = None, password: str = "password123") -> dict[str, str]:
        """Register + log in; returns auth headers."""
        self._n += 1
        email = email or f"user{self._n}@example.com"
        assert self.c.post("/auth/register", json={"email": email, "password": password}).status_code == 201
        r = self.c.post("/auth/login", data={"username": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def workspace(self, headers: dict[str, str], name: str = "Test workspace") -> str:
        r = self.c.post("/workspaces", json={"name": name}, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def upload(self, headers: dict[str, str], ws: str, pages: list[str], filename: str = "doc.pdf") -> dict:
        r = self.c.post(
            f"/workspaces/{ws}/documents",
            files={"file": (filename, make_pdf(pages), "application/pdf")},
            headers=headers,
        )
        assert r.status_code == 202, r.text
        # Celery is eager: processing already finished; read the final status.
        return self.c.get(f"/workspaces/{ws}/documents/{r.json()['id']}", headers=headers).json()


@pytest.fixture
def api(client: TestClient) -> Api:
    return Api(client)


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for body in pages:
        page = doc.new_page()
        if body:
            page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), body, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def parse_sse(body: str) -> list[tuple[str, object]]:
    import json

    events = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        name, data = "message", []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].lstrip(" "))
        if data:
            events.append((name, json.loads("\n".join(data))))
    return events
