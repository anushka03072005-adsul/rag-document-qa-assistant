"""Application settings, loaded from environment variables (and .env in dev)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DocMind API"
    environment: str = "development"

    # Infrastructure
    database_url: str = "postgresql+psycopg://docmind:docmind@127.0.0.1:5432/docmind"
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Auth
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    # Comma-separated list of allowed frontend origins
    cors_origins: str = "http://localhost:5173"

    # Uploads: files are stored under upload_dir/<workspace_id>/<document_id>.pdf
    upload_dir: Path = REPO_ROOT / "storage" / "uploads"
    max_upload_mb: int = 25

    # Ingestion. Chunk size/overlap match the legacy system (1000/200 chars)
    # so the Phase 4 comparison changes one thing at a time.
    chunk_size: int = 1000
    chunk_overlap: int = 200
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dim: int = 384  # must match the chunks.embedding column
    embedding_batch_size: int = 32

    # Retrieval. mode: vector | hybrid | hybrid_rerank
    retrieval_mode: str = "hybrid_rerank"
    retrieval_top_k: int = 5  # chunks given to the LLM
    retrieval_candidates: int = 20  # per search method, before fusion/reranking
    rrf_k: int = 60  # standard RRF constant
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"

    # LLM (Groq). Same model as the legacy system, so Phase 4 compares retrieval, not models.
    groq_api_key: str | None = None
    llm_model: str = "openai/gpt-oss-20b"
    llm_reasoning_effort: str = "low"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 1024
    history_turns: int = 6  # recent messages used to rewrite follow-up questions

    # Logging. format: text (readable, for dev) | json (one object per line, for log collectors)
    log_level: str = "INFO"
    log_format: str = "text"

    # Rate limits (fixed windows, counted in Redis). They protect the free LLM
    # quota and stop password guessing; set rate_limit_enabled=false to turn off.
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 10  # login/register/refresh, per client IP
    rate_limit_questions_per_minute: int = 15  # chat questions, per user
    rate_limit_uploads_per_hour: int = 30  # document uploads, per user

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, v: str) -> str:
        """Hosted databases (e.g. Neon) hand out postgres:// or postgresql:// URLs;
        SQLAlchemy needs the driver named, so accept those and add it."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
