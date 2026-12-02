from __future__ import annotations

import uuid

from app.db.session import SessionLocal
from app.services.ingestion import ingest_document
from app.worker.celery_app import celery_app


@celery_app.task(name="documents.ingest")
def ingest_document_task(document_id: str) -> None:
    with SessionLocal() as db:
        ingest_document(db, uuid.UUID(document_id))
