from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .database import get_db
from .models import Profile, User
from .security import decode_access_token
from .services.profile_store import empty_profile


def api_error(status_code: int, code: str, message: str, *, extra: dict | None = None, headers: dict | None = None) -> HTTPException:
    detail: dict = {"code": code, "message": message}
    if extra:
        for k, v in extra.items():
            detail.setdefault(k, v)
    return HTTPException(status_code=status_code, detail=detail, headers=headers)


def _unauthorized(code: str, message: str) -> HTTPException:
    return api_error(401, code, message, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorized("not_authenticated", "Sign in to continue.")
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_access_token(token)
    if not payload:
        raise _unauthorized("invalid_token", "Your session has expired. Sign in again.")
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        raise _unauthorized("invalid_token", "Your session has expired. Sign in again.")
    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized("invalid_token", "Your session is no longer valid. Sign in again.")
    token_ver = payload.get("ver")
    if not isinstance(token_ver, int) or token_ver != int(user.token_version or 0):
        raise _unauthorized("session_expired", "Your password changed or you signed out. Sign in again.")
    return user


def ensure_profile(db: Session, user: User) -> Profile:
    profile = db.get(Profile, user.id)
    if profile is None:
        profile = Profile(user_id=user.id, data=empty_profile(), revision=0)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile
