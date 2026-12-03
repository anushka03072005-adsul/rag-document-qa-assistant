"""DocMind API entrypoint.  Run:  uvicorn app.main:app --reload  (from backend/)"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import auth, chat, documents, evals, health, workspaces

log = logging.getLogger(__name__)


def _warm_models() -> None:
    """Load the embedding model (and reranker if used) so the first question
    does not pay the ~10 s model-load cost. Runs in a background thread so the
    API starts serving immediately; a failure only means a slower first query."""
    try:
        from app.services.embeddings import get_model
        from app.services.retrieval import RetrievalMode, get_reranker

        get_model()
        if get_settings().retrieval_mode == RetrievalMode.hybrid_rerank.value:
            get_reranker()
        log.info("models warmed up")
    except Exception:
        log.exception("model warm-up failed; models will load on first use")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    threading.Thread(target=_warm_models, name="model-warmup", daemon=True).start()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)
    app.include_router(documents.router)
    app.include_router(chat.router)
    app.include_router(evals.router)
    return app


app = create_app()
