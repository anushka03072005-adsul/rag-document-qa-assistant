"""Sentence-Transformers embeddings, loaded once per process.

Used by the ingestion worker now and by query-time retrieval in Phase 3, so
documents and queries are always embedded by the same model.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from app.core.config import get_settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    # Imported lazily: torch is heavy and the API should start fast.
    from sentence_transformers import SentenceTransformer

    settings = get_settings()
    model = SentenceTransformer(settings.embedding_model, device="cpu")
    dim = model.get_embedding_dimension()  # sentence-transformers >= 5 name
    if dim != settings.embedding_dim:
        raise RuntimeError(
            f"{settings.embedding_model} produces {dim}-dim vectors but the database "
            f"column is {settings.embedding_dim}-dim; a migration is required to switch models."
        )
    return model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """L2-normalised embeddings, so cosine distance in pgvector is well-defined."""
    if not texts:
        return []
    vectors = get_model().encode(
        texts,
        batch_size=get_settings().embedding_batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return vectors.tolist()
