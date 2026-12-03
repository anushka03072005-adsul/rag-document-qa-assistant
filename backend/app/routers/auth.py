from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.security import InvalidToken, decode_token
from app.deps import CurrentUser, DbSession, limit_auth
from app.models import User
from app.schemas.auth import RefreshRequest, RegisterRequest, TokenPair, UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

# Unauthenticated endpoints are limited per IP (see deps.limit_auth).
_limited = [Depends(limit_auth)]


@router.post("/register", response_model=UserOut, dependencies=_limited, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: DbSession) -> User:
    try:
        return auth_service.register(db, body.email, body.password)
    except auth_service.EmailTaken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered") from None


@router.post("/login", response_model=TokenPair, dependencies=_limited)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> TokenPair:
    """OAuth2 password form (field `username` = email) so Swagger's Authorize button works."""
    user = auth_service.authenticate(db, form.username, form.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return auth_service.issue_tokens(user)


@router.post("/refresh", response_model=TokenPair, dependencies=_limited)
def refresh(body: RefreshRequest, db: DbSession) -> TokenPair:
    try:
        user_id = decode_token(body.refresh_token, "refresh")
    except InvalidToken:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token") from None
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    return auth_service.issue_tokens(user)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user
