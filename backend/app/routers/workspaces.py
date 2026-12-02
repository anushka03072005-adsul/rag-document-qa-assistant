from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.deps import CurrentUser, DbSession, Membership, OwnerMembership
from app.schemas.workspace import MemberInvite, MemberOut, WorkspaceCreate, WorkspaceOut
from app.services import workspaces as ws_service

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(body: WorkspaceCreate, user: CurrentUser, db: DbSession) -> WorkspaceOut:
    return ws_service.create_workspace(db, user, body.name)


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(user: CurrentUser, db: DbSession) -> list[WorkspaceOut]:
    return ws_service.list_workspaces(db, user)


@router.get("/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(member: Membership, db: DbSession) -> WorkspaceOut:
    return ws_service.get_workspace(db, member)


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
def list_members(member: Membership, db: DbSession) -> list[MemberOut]:
    return ws_service.list_members(db, member.workspace_id)


@router.post("/{workspace_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def invite_member(body: MemberInvite, owner: OwnerMembership, db: DbSession) -> MemberOut:
    try:
        return ws_service.add_member(db, owner.workspace_id, body.email)
    except ws_service.UserNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No user with that email") from None
    except ws_service.AlreadyMember:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already a member") from None
