"""Application settings, loaded from environment variables (and .env in dev)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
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

    # Retrieval (used from Phase 2 on; the DB column dimension must match)
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dim: int = 384

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
