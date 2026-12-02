"""Document CRUD. Every query is filtered by workspace_id, so a document id from
another workspace behaves exactly like one that does not exist."""

from __future__ import annotations

import logging
import uuid
from pathlib import PurePath
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Chunk, Document, DocumentStatus, User, WorkspaceMember, WorkspaceRole
from app.schemas.document import DocumentOut
from app.services import storage

log = logging.getLogger(__name__)


class DocumentNotFound(Exception):
    pass


class NotAllowed(Exception):
    pass


def upload_document(
    db: Session, member: WorkspaceMember, user: User, filename: str | None, src: BinaryIO
) -> DocumentOut:
    if not (filename or "").lower().endswith(".pdf"):
        raise storage.UploadRejected("Only .pdf files are supported.", 415)

    doc_id = uuid.uuid4()
    path = storage.document_path(member.workspace_id, doc_id)
    size = storage.save_pdf(src, path)  # validates signature + size

    doc = Document(
        id=doc_id,
        workspace_id=member.workspace_id,
        filename=_display_name(filename),
        storage_path=str(path),
        size_bytes=size,
        status=DocumentStatus.queued,
        uploaded_by=user.id,
    )
    db.add(doc)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_file(path)
        raise

    _enqueue(db, doc)
    return get_document(db, member.workspace_id, doc.id)


def list_documents(db: Session, workspace_id: uuid.UUID) -> list[DocumentOut]:
    rows = db.execute(_with_chunk_count().where(Document.workspace_id == workspace_id).order_by(Document.created_at.desc()))
    return [_to_out(d, n) for d, n in rows.all()]


def get_document(db: Session, workspace_id: uuid.UUID, document_id: uuid.UUID) -> DocumentOut:
    row = db.execute(
        _with_chunk_count().where(Document.workspace_id == workspace_id, Document.id == document_id)
    ).first()
    if row is None:
        raise DocumentNotFound
    return _to_out(*row)


def delete_document(db: Session, member: WorkspaceMember, document_id: uuid.UUID) -> None:
    """Owner or the original uploader may delete. Chunks go via ON DELETE CASCADE."""
    doc = db.scalar(
        select(Document).where(Document.workspace_id == member.workspace_id, Document.id == document_id)
    )
    if doc is None:
        raise DocumentNotFound
    if member.role != WorkspaceRole.owner and doc.uploaded_by != member.user_id:
        raise NotAllowed
    path = doc.storage_path
    db.delete(doc)
    db.commit()
    storage.delete_file(path)


def _enqueue(db: Session, doc: Document) -> None:
    from app.worker.tasks import ingest_document_task  # avoid importing Celery at module load

    try:
        ingest_document_task.apply_async(
            args=[str(doc.id)],
            retry=True,
            retry_policy={"max_retries": 2, "interval_start": 0, "interval_step": 0.5, "interval_max": 1},
        )
    except Exception:
        log.exception("could not enqueue document %s", doc.id)
        doc.status = DocumentStatus.failed
        doc.error = "Could not queue the document for processing. Please try again."
        db.commit()


def _with_chunk_count():  # type: ignore[no-untyped-def]
    return (
        select(Document, func.count(Chunk.id))
        .outerjoin(Chunk, Chunk.document_id == Document.id)
        .group_by(Document.id)
    )


def _display_name(filename: str | None) -> str:
    # Keep only the final path component; it is shown to users, never used as a path.
    name = PurePath((filename or "document.pdf").replace("\\", "/")).name or "document.pdf"
    return name[:255]


def _to_out(doc: Document, chunk_count: int) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        workspace_id=doc.workspace_id,
        filename=doc.filename,
        size_bytes=doc.size_bytes,
        status=doc.status,
        error=doc.error,
        page_count=doc.page_count,
        chunk_count=chunk_count,
        uploaded_by=doc.uploaded_by,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )
