"""FastAPI dependencies: current user and workspace access checks.

Every workspace-scoped route goes through `get_membership`, which is the single
place that enforces "you can only touch workspaces you belong to".
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import InvalidToken, decode_token
from app.db.session import get_db
from app.models import User, WorkspaceMember, WorkspaceRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(db: DbSession, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = decode_token(token, "access")
    except InvalidToken:
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_membership(workspace_id: uuid.UUID, user: CurrentUser, db: DbSession) -> WorkspaceMember:
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id
        )
    )
    if member is None:
        # 404, not 403: don't reveal that a workspace you can't see exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return member


Membership = Annotated[WorkspaceMember, Depends(get_membership)]


def require_owner(member: Membership) -> WorkspaceMember:
    if member.role != WorkspaceRole.owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the workspace owner can do this")
    return member


OwnerMembership = Annotated[WorkspaceMember, Depends(require_owner)]
