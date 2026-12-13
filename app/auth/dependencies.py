"""Authenticate either explicit bearer credentials or a browser session cookie."""

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import decode_access_token
from app.database import get_db
from app.models.user import User

COOKIE_NAME = "access_token"
bearer_scheme = HTTPBearer(auto_error=False)
cookie_scheme = APIKeyCookie(name=COOKIE_NAME, auto_error=False)


def resolve_user(db: Session, authorization: str | None, cookie: str | None) -> User:
    unauthorized = HTTPException(
        401, "Could not validate credentials", headers={"WWW-Authenticate": "Bearer"}
    )
    if authorization is not None:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() != "bearer" or not value:
            raise unauthorized
        token = value
    else:
        token = cookie
    claims = decode_access_token(token) if token else None
    if claims is None:
        raise unauthorized
    user = db.scalar(
        select(User)
        .where(User.id == claims.sub)
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active or user.token_version != claims.ver:
        raise unauthorized
    return user


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    cookie: str | None = Depends(cookie_scheme),
) -> User:
    return resolve_user(db, request.headers.get("authorization"), cookie)


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


def get_verified_user(current_user: User = Depends(get_current_active_user)) -> User:
    if not current_user.is_verified:
        raise HTTPException(403, "Confirm your email to use saved calculations.")
    return current_user
