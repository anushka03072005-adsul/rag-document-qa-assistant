"""Workspace-scoped retrieval: vector, keyword, RRF fusion, cross-encoder rerank.

    vector         pgvector cosine search only (closest to the legacy system)
    hybrid         vector + Postgres full-text, merged with Reciprocal Rank Fusion
    hybrid_rerank  hybrid candidates re-scored by a cross-encoder

Every query filters on chunks.workspace_id, so results can never come from
another workspace.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from enum import Enum
from functools import lru_cache
from typing import TYPE_CHECKING

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Chunk, Document
from app.services.embeddings import embed_texts

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


class RetrievalMode(str, Enum):
    vector = "vector"
    hybrid = "hybrid"
    hybrid_rerank = "hybrid_rerank"


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    page_number: int
    chunk_index: int
    content: str
    score: float  # meaning depends on the stage: similarity, RRF score or rerank score
    vector_rank: int | None = None
    keyword_rank: int | None = None


# ---------------------------------------------------------------- searches


def vector_search(db: Session, workspace_id: uuid.UUID, query_vec: list[float], k: int) -> list[RetrievedChunk]:
    # pgvector >= 0.8: keep scanning the HNSW index until k rows pass the
    # workspace filter (otherwise a filtered HNSW scan can return < k rows).
    db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))
    distance = Chunk.embedding.cosine_distance(query_vec).label("distance")
    rows = db.execute(
        select(Chunk.id, Chunk.document_id, Chunk.page_number, Chunk.chunk_index, Chunk.content, distance)
        .where(Chunk.workspace_id == workspace_id)
        .order_by(distance)
        .limit(k)
    ).all()
    names = _filenames(db, {r.document_id for r in rows})
    return [
        RetrievedChunk(
            chunk_id=r.id,
            document_id=r.document_id,
            filename=names[r.document_id],
            page_number=r.page_number,
            chunk_index=r.chunk_index,
            content=r.content,
            score=1.0 - float(r.distance),  # cosine similarity
            vector_rank=i,
        )
        for i, r in enumerate(rows, start=1)
    ]


# Natural-language questions rarely contain *every* term of a passage, so the
# words are OR-ed (plainto_tsquery ANDs them). ts_rank_cd still rewards chunks
# that match more of the terms, closer together.
_KEYWORD_SQL = text(
    """
    WITH q AS (
        SELECT NULLIF(replace(plainto_tsquery('english', :query)::text, '&', '|'), '')::tsquery AS tsq
    )
    SELECT c.id, c.document_id, c.page_number, c.chunk_index, c.content,
           ts_rank_cd(c.tsv, q.tsq) AS rank
    FROM chunks c, q
    WHERE c.workspace_id = :workspace_id AND q.tsq IS NOT NULL AND c.tsv @@ q.tsq
    ORDER BY rank DESC, c.id
    LIMIT :k
    """
)


def keyword_search(db: Session, workspace_id: uuid.UUID, query: str, k: int) -> list[RetrievedChunk]:
    rows = db.execute(_KEYWORD_SQL, {"query": query, "workspace_id": workspace_id, "k": k}).all()
    names = _filenames(db, {r.document_id for r in rows})
    return [
        RetrievedChunk(
            chunk_id=r.id,
            document_id=r.document_id,
            filename=names[r.document_id],
            page_number=r.page_number,
            chunk_index=r.chunk_index,
            content=r.content,
            score=float(r.rank),
            keyword_rank=i,
        )
        for i, r in enumerate(rows, start=1)
    ]


# ---------------------------------------------------------------- fusion + rerank


def rrf_merge(result_lists: list[list[RetrievedChunk]], k: int = 60) -> list[RetrievedChunk]:
    """Reciprocal Rank Fusion: score(chunk) = sum over lists of 1 / (k + rank).

    Uses only ranks, so the incomparable raw scores of cosine similarity and
    ts_rank never need to be normalised against each other.
    """
    scores: dict[int, float] = {}
    merged: dict[int, RetrievedChunk] = {}
    for results in result_lists:
        for rank, item in enumerate(results, start=1):
            scores[item.chunk_id] = scores.get(item.chunk_id, 0.0) + 1.0 / (k + rank)
            prev = merged.get(item.chunk_id)
            merged[item.chunk_id] = (
                item
                if prev is None
                else replace(
                    prev,
                    vector_rank=prev.vector_rank or item.vector_rank,
                    keyword_rank=prev.keyword_rank or item.keyword_rank,
                )
            )
    ordered = sorted(scores, key=lambda cid: (-scores[cid], cid))
    return [replace(merged[cid], score=scores[cid]) for cid in ordered]


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder:
    from sentence_transformers import CrossEncoder

    return CrossEncoder(get_settings().reranker_model, device="cpu")


def rerank(query: str, candidates: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """A cross-encoder reads (query, chunk) together, which is far more precise
    than comparing two independently computed embeddings, but too slow to run
    over the whole workspace; hence it only re-orders the fused candidates."""
    if not candidates:
        return []
    scores = get_reranker().predict([(query, c.content) for c in candidates], show_progress_bar=False)
    rescored = [replace(c, score=float(s)) for c, s in zip(candidates, scores, strict=True)]
    return sorted(rescored, key=lambda c: -c.score)


# ---------------------------------------------------------------- entry point


def retrieve(
    db: Session,
    workspace_id: uuid.UUID,
    query: str,
    mode: RetrievalMode | None = None,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    settings = get_settings()
    mode = mode or RetrievalMode(settings.retrieval_mode)
    top_k = top_k or settings.retrieval_top_k
    n_candidates = max(settings.retrieval_candidates, top_k)

    query_vec = embed_texts([query])[0]
    if mode is RetrievalMode.vector:
        return vector_search(db, workspace_id, query_vec, top_k)

    fused = rrf_merge(
        [
            vector_search(db, workspace_id, query_vec, n_candidates),
            keyword_search(db, workspace_id, query, n_candidates),
        ],
        k=settings.rrf_k,
    )
    if mode is RetrievalMode.hybrid:
        return fused[:top_k]
    return rerank(query, fused[:n_candidates])[:top_k]


def _filenames(db: Session, document_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not document_ids:
        return {}
    rows = db.execute(select(Document.id, Document.filename).where(Document.id.in_(document_ids))).all()
    return {r.id: r.filename for r in rows}
