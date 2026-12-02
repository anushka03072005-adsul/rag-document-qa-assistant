from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, Workspace, WorkspaceMember, WorkspaceRole
from app.schemas.workspace import MemberOut, WorkspaceOut


class UserNotFound(Exception):
    pass


class AlreadyMember(Exception):
    pass


def create_workspace(db: Session, owner: User, name: str) -> WorkspaceOut:
    ws = Workspace(name=name.strip(), owner_id=owner.id)
    ws.members.append(WorkspaceMember(user_id=owner.id, role=WorkspaceRole.owner))
    db.add(ws)
    db.commit()
    db.refresh(ws)
    return _to_out(ws, WorkspaceRole.owner)


def list_workspaces(db: Session, user: User) -> list[WorkspaceOut]:
    rows = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.desc())
    ).all()
    return [_to_out(ws, role) for ws, role in rows]


def get_workspace(db: Session, member: WorkspaceMember) -> WorkspaceOut:
    ws = db.get(Workspace, member.workspace_id)
    assert ws is not None  # membership row has a FK to it
    return _to_out(ws, member.role)


def list_members(db: Session, workspace_id: uuid.UUID) -> list[MemberOut]:
    rows = db.execute(
        select(WorkspaceMember, User.email)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at)
    ).all()
    return [
        MemberOut(user_id=m.user_id, email=email, role=m.role, joined_at=m.created_at) for m, email in rows
    ]


def add_member(db: Session, workspace_id: uuid.UUID, email: str) -> MemberOut:
    """Basic invite: the invitee must already have an account and joins as a member."""
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise UserNotFound
    if db.get(WorkspaceMember, (workspace_id, user.id)) is not None:
        raise AlreadyMember
    member = WorkspaceMember(workspace_id=workspace_id, user_id=user.id, role=WorkspaceRole.member)
    db.add(member)
    db.commit()
    db.refresh(member)
    return MemberOut(user_id=user.id, email=user.email, role=member.role, joined_at=member.created_at)


def _to_out(ws: Workspace, role: WorkspaceRole) -> WorkspaceOut:
    return WorkspaceOut(id=ws.id, name=ws.name, owner_id=ws.owner_id, created_at=ws.created_at, role=role)
