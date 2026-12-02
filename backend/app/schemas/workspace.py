from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.workspace import WorkspaceRole


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    owner_id: uuid.UUID
    created_at: datetime
    role: WorkspaceRole  # the *caller's* role in this workspace


class MemberInvite(BaseModel):
    email: EmailStr


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: EmailStr
    role: WorkspaceRole
    joined_at: datetime
