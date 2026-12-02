"""Saving uploaded PDFs to disk safely.

The client's filename and Content-Type are never trusted: the file is stored
under a server-generated path, and is accepted only if its first bytes are the
PDF signature and it stays under the size limit.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings

PDF_MAGIC = b"%PDF-"
_READ_SIZE = 1024 * 1024


class UploadRejected(Exception):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def document_path(workspace_id: uuid.UUID, document_id: uuid.UUID) -> Path:
    return get_settings().upload_dir / str(workspace_id) / f"{document_id}.pdf"


def save_pdf(src: BinaryIO, dest: Path) -> int:
    """Stream `src` to `dest`; return its size. Raises UploadRejected if invalid."""
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    size = 0
    try:
        with tmp.open("wb") as out:
            first = True
            while block := src.read(_READ_SIZE):
                if first and not block.startswith(PDF_MAGIC):
                    raise UploadRejected("File is not a PDF.", 415)
                first = False
                size += len(block)
                if size > max_bytes:
                    raise UploadRejected(f"File is larger than {get_settings().max_upload_mb} MB.", 413)
                out.write(block)
        if size == 0:
            raise UploadRejected("File is empty.", 400)
        tmp.replace(dest)
        return size
    finally:
        tmp.unlink(missing_ok=True)


def delete_file(path: str | Path) -> None:
    Path(path).unlink(missing_ok=True)
