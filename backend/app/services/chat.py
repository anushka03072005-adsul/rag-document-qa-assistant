"""Conversations and the question -> retrieve -> stream answer turn.

Conversations are private: a user only ever sees their own conversations, and
only inside a workspace they belong to.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import groq
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import Conversation, Message, MessageRole, User, WorkspaceMember
from app.services import llm
from app.services.retrieval import RetrievalMode, RetrievedChunk, retrieve

log = logging.getLogger(__name__)


class ConversationNotFound(Exception):
    pass


# ---------------------------------------------------------------- CRUD


def create_conversation(db: Session, member: WorkspaceMember, user: User, title: str | None) -> Conversation:
    conv = Conversation(workspace_id=member.workspace_id, user_id=user.id, title=(title or "New conversation").strip())
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, workspace_id: uuid.UUID, user: User) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation)
            .where(Conversation.workspace_id == workspace_id, Conversation.user_id == user.id)
            .order_by(Conversation.created_at.desc())
        )
    )


def get_conversation(db: Session, workspace_id: uuid.UUID, user: User, conversation_id: uuid.UUID) -> Conversation:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.workspace_id == workspace_id,
            Conversation.user_id == user.id,
        )
    )
    if conv is None:
        raise ConversationNotFound
    return conv


def list_messages(db: Session, conversation_id: uuid.UUID) -> list[Message]:
    return list(
        db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id))
    )


def delete_conversation(db: Session, conv: Conversation) -> None:
    db.delete(conv)
    db.commit()


# ---------------------------------------------------------------- one chat turn


@dataclass
class _Timer:
    start: float

    def ms(self) -> int:
        return int((time.perf_counter() - self.start) * 1000)


def stream_turn(
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    question: str,
    mode: RetrievalMode | None,
    started_at: float,
) -> Iterator[tuple[str, Any]]:
    """Run one turn and yield (event, data) pairs for the SSE stream:

    query -> sources -> token* -> done      (or error at any point)

    Uses its own DB session because it runs while the response is streaming.
    """
    timer = _Timer(started_at)
    settings = get_settings()
    with SessionLocal() as db:
        try:
            history = [
                (m.role.value, m.content) for m in list_messages(db, conversation_id)[-settings.history_turns :]
            ]
            db.add(Message(conversation_id=conversation_id, role=MessageRole.user, content=question))
            conv = db.get(Conversation, conversation_id)
            if conv is not None and not history and conv.title == "New conversation":
                conv.title = _title_from(question)
            db.commit()

            standalone = llm.rewrite_question(question, history) if history else question
            sources = retrieve(db, workspace_id, standalone, mode)
            db.rollback()  # end the read transaction (and its SET LOCALs)
            retrieval_ms = timer.ms()
            yield "query", {"standalone_question": standalone, "rewritten": standalone != question}
            yield "sources", [_source_dict(s) for s in sources]

            parts: list[str] = []
            first_token_ms: int | None = None
            if sources:
                for token in llm.stream_answer(standalone, sources):
                    if first_token_ms is None:
                        first_token_ms = timer.ms()
                    parts.append(token)
                    yield "token", {"text": token}
            else:  # empty workspace: nothing to ground an answer in
                parts.append(llm.IDK_ANSWER)
                yield "token", {"text": llm.IDK_ANSWER}

            answer = "".join(parts).strip()
            citations, unverified = llm.extract_citations(answer, sources)
            if unverified:
                log.warning("conversation %s: unverified citations %s", conversation_id, unverified)
            latency_ms = timer.ms()
            msg = Message(
                conversation_id=conversation_id,
                role=MessageRole.assistant,
                content=answer,
                citations=[c.as_dict() for c in citations],
                latency_ms=latency_ms,
            )
            db.add(msg)
            db.commit()
            log.info(
                "turn conv=%s mode=%s retrieval_ms=%d first_token_ms=%s total_ms=%d",
                conversation_id, (mode or settings.retrieval_mode), retrieval_ms, first_token_ms, latency_ms,
            )
            yield "done", {
                "message_id": msg.id,
                "citations": [c.as_dict() for c in citations],
                "unverified_citations": unverified,
                "latency_ms": latency_ms,
                "retrieval_ms": retrieval_ms,
                "first_token_ms": first_token_ms,
            }
        except llm.LLMUnavailable:
            db.rollback()
            yield "error", {"detail": "The language model is not configured on the server."}
        except groq.RateLimitError:
            db.rollback()
            log.warning("LLM rate limit hit (conversation %s)", conversation_id)
            yield "error", {"detail": "The AI service is at its usage limit right now. Please try again in a few minutes."}
        except groq.APIConnectionError:
            db.rollback()
            yield "error", {"detail": "Could not reach the AI service. Please try again."}
        except Exception:
            db.rollback()
            log.exception("chat turn failed (conversation %s)", conversation_id)
            yield "error", {"detail": "Something went wrong while answering. Please try again."}


def _source_dict(s: RetrievedChunk) -> dict[str, Any]:
    return {
        "chunk_id": s.chunk_id,
        "document_id": str(s.document_id),
        "filename": s.filename,
        "page_number": s.page_number,
        "score": round(s.score, 4),
        "snippet": llm._snippet(s.content),
    }


def _title_from(question: str) -> str:
    q = " ".join(question.split())
    return q if len(q) <= 80 else q[:80].rsplit(" ", 1)[0] + "…"
