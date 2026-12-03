from __future__ import annotations

import uuid

from app.core.logging import request_id_var
from app.db.session import SessionLocal
from app.services.ingestion import ingest_document
from app.worker.celery_app import celery_app


@celery_app.task(name="documents.ingest")
def ingest_document_task(document_id: str) -> None:
    token = request_id_var.set(f"doc-{document_id[:8]}")  # tags this task's log lines
    try:
        with SessionLocal() as db:
            ingest_document(db, uuid.UUID(document_id))
    finally:
        request_id_var.reset(token)
