"""PDF -> pages -> chunks -> embeddings -> rows in `chunks`.

Replaces the legacy FAISS ingestion (legacy/src/data_loader.py, embedding.py,
vectorstore.py). Kept from it: the RecursiveCharacterTextSplitter with the same
1000/200 settings and the all-MiniLM-L6-v2 model. Changed: PyMuPDF instead of
PyPDFLoader, chunking is done per page so every chunk keeps its page number,
and vectors go to Postgres (pgvector) instead of a FAISS file + pickle.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Chunk, Document, DocumentStatus
from app.services.embeddings import embed_texts

log = logging.getLogger(__name__)


class IngestionError(Exception):
    """A problem with the document itself; the message is safe to show the user."""


@dataclass(frozen=True)
class PageText:
    page_number: int  # 1-indexed
    text: str


@dataclass(frozen=True)
class ChunkText:
    page_number: int
    chunk_index: int  # position within the whole document
    content: str


def parse_pdf(path: Path) -> list[PageText]:
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise IngestionError("The file could not be opened as a PDF.") from e
    with doc:
        if doc.needs_pass:
            raise IngestionError("The PDF is password-protected.")
        pages = [PageText(i + 1, _clean(page.get_text("text"))) for i, page in enumerate(doc)]
    if not any(p.text.strip() for p in pages):
        raise IngestionError("No extractable text found (scanned PDFs need OCR, which is not supported yet).")
    return pages


def chunk_pages(pages: list[PageText], chunk_size: int, chunk_overlap: int) -> list[ChunkText]:
    """Split each page separately so a chunk never straddles two pages."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", " ", ""],
    )
    chunks: list[ChunkText] = []
    for page in pages:
        for piece in splitter.split_text(page.text):
            if piece.strip():
                chunks.append(ChunkText(page.page_number, len(chunks), piece.strip()))
    return chunks


def ingest_document(db: Session, document_id: uuid.UUID) -> None:
    """Run the full pipeline for one document, updating its status as it goes."""
    doc = db.get(Document, document_id)
    if doc is None:
        log.info("document %s no longer exists; skipping", document_id)
        return

    doc.status = DocumentStatus.processing
    doc.error = None
    db.commit()

    try:
        settings = get_settings()
        pages = parse_pdf(Path(doc.storage_path))
        pieces = chunk_pages(pages, settings.chunk_size, settings.chunk_overlap)
        vectors = embed_texts([p.content for p in pieces])

        # Idempotent: a retried task replaces whatever a previous attempt wrote.
        db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
        db.add_all(
            Chunk(
                document_id=doc.id,
                workspace_id=doc.workspace_id,
                page_number=p.page_number,
                chunk_index=p.chunk_index,
                content=p.content,
                embedding=v,
            )
            for p, v in zip(pieces, vectors, strict=True)
        )
        doc.page_count = len(pages)
        doc.status = DocumentStatus.ready
        db.commit()
        log.info("document %s ready: %d pages, %d chunks", doc.id, len(pages), len(pieces))
    except Exception as e:
        db.rollback()
        if isinstance(e, IngestionError):  # a bad document, not a bug: no traceback needed
            message = str(e)
            log.warning("document %s rejected: %s", document_id, message)
        else:
            message = "Processing failed due to an internal error."
            log.exception("document %s failed", document_id)
        doc = db.get(Document, document_id)
        if doc is not None:  # may have been deleted mid-processing
            doc.status = DocumentStatus.failed
            doc.error = message
            db.commit()


def _clean(text: str) -> str:
    # Postgres text columns cannot store NUL bytes, which some PDFs contain.
    return text.replace("\x00", "")
