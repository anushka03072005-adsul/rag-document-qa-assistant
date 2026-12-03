from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.deps import CurrentUser, DbSession, Membership, limit_uploads
from app.schemas.document import DocumentOut
from app.services import documents as doc_service
from app.services.storage import UploadRejected

router = APIRouter(prefix="/workspaces/{workspace_id}/documents", tags=["documents"])

_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")


@router.post(
    "",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_uploads)],
)
def upload_document(
    member: Membership, user: CurrentUser, db: DbSession, file: UploadFile = File(...)
) -> DocumentOut:
    """Store the PDF and queue it for background processing (202: not ready yet)."""
    try:
        return doc_service.upload_document(db, member, user, file.filename, file.file)
    except UploadRejected as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from None


@router.get("", response_model=list[DocumentOut])
def list_documents(member: Membership, db: DbSession) -> list[DocumentOut]:
    return doc_service.list_documents(db, member.workspace_id)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: uuid.UUID, member: Membership, db: DbSession) -> DocumentOut:
    try:
        return doc_service.get_document(db, member.workspace_id, document_id)
    except doc_service.DocumentNotFound:
        raise _NOT_FOUND from None


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, member: Membership, db: DbSession) -> None:
    try:
        doc_service.delete_document(db, member, document_id)
    except doc_service.DocumentNotFound:
        raise _NOT_FOUND from None
    except doc_service.NotAllowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only the owner or the uploader can delete this document"
        ) from None
