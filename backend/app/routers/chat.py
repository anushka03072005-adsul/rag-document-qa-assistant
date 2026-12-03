from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.deps import CurrentUser, DbSession, Membership, limit_questions
from app.models import Conversation, Message
from app.schemas.chat import (
    ConversationCreate,
    ConversationOut,
    MessageCreate,
    MessageOut,
    RetrievedChunkOut,
    RetrieveRequest,
)
from app.services import chat as chat_service
from app.services.retrieval import retrieve

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["chat"])


def get_own_conversation(
    conversation_id: uuid.UUID, member: Membership, user: CurrentUser, db: DbSession
) -> Conversation:
    """Resolved before the stream starts, so a bad id is a real 404 response."""
    try:
        return chat_service.get_conversation(db, member.workspace_id, user, conversation_id)
    except chat_service.ConversationNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found") from None


OwnConversation = Annotated[Conversation, Depends(get_own_conversation)]


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(body: ConversationCreate, member: Membership, user: CurrentUser, db: DbSession) -> Conversation:
    return chat_service.create_conversation(db, member, user, body.title)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(member: Membership, user: CurrentUser, db: DbSession) -> list[Conversation]:
    return chat_service.list_conversations(db, member.workspace_id, user)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(conv: OwnConversation, db: DbSession) -> list[Message]:
    return chat_service.list_messages(db, conv.id)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conv: OwnConversation, db: DbSession) -> None:
    chat_service.delete_conversation(db, conv)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_class=EventSourceResponse,
    dependencies=[Depends(limit_questions)],
)
def send_message(body: MessageCreate, conv: OwnConversation) -> Iterator[ServerSentEvent]:
    """Ask a question; the answer streams back as Server-Sent Events:

    - `query`   {standalone_question, rewritten}
    - `sources` [{chunk_id, document_id, filename, page_number, score, snippet}]
    - `token`   {text}  (many)
    - `done`    {message_id, citations, unverified_citations, latency_ms, retrieval_ms, first_token_ms}
    - `error`   {detail}
    """
    started = time.perf_counter()
    for event, data in chat_service.stream_turn(conv.id, conv.workspace_id, body.content, body.mode, started):
        yield ServerSentEvent(event=event, data=data)


@router.post("/retrieve", response_model=list[RetrievedChunkOut], dependencies=[Depends(limit_questions)])
def retrieve_chunks(body: RetrieveRequest, member: Membership, db: DbSession) -> list[RetrievedChunkOut]:
    """Retrieval only (no LLM): useful for debugging and evaluation."""
    results = retrieve(db, member.workspace_id, body.query, body.mode, body.top_k)
    return [RetrievedChunkOut(**r.__dict__) for r in results]
