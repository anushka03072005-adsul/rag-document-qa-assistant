from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.chat import MessageRole
from app.services.retrieval import RetrievalMode


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    created_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    mode: RetrievalMode | None = None  # override the configured retrieval mode (for comparison)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: MessageRole
    content: str
    citations: list[dict[str, Any]] | None
    latency_ms: int | None
    created_at: datetime


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    mode: RetrievalMode | None = None
    top_k: int | None = Field(default=None, ge=1, le=50)


class RetrievedChunkOut(BaseModel):
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    page_number: int
    chunk_index: int
    content: str
    score: float
    vector_rank: int | None
    keyword_rank: int | None
