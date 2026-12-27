from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import api_error, ensure_profile, get_current_user
from ..models import AuditEvent, Profile, User, utcnow
from ..schemas import AuthOut, ChangePasswordIn, ForgotPasswordIn, LoginIn, RegisterIn, ResetPasswordIn
from ..security import (
    create_access_token,
    generate_reset_token,
    hash_password,
    hash_reset_token,
    verify_password,
)
from ..services.profile_store import empty_profile

router = APIRouter(prefix="/auth", tags=["auth"])


def _norm_email(email: str) -> str:
    return (email or "").strip().lower()


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _find_by_email(db: Session, email: str) -> User | None:
    return db.query(User).filter(func.lower(User.email) == _norm_email(email)).first()


def _auth_payload(user: User) -> dict:
    return {
        "access_token": create_access_token(user.id, int(user.token_version or 0)),
        "token_type": "bearer",
        "user": user,
    }


@router.post("/register", response_model=AuthOut, status_code=201)
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    email = _norm_email(payload.email)
    name = " ".join((payload.name or "").split())
    if not name:
        raise api_error(422, "name_required", "Tell us your name so it can appear on your resume.")
    if _find_by_email(db, email) is not None:
        raise api_error(409, "email_taken", "An account with this email already exists. Sign in instead.")
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        name=name[:200],
        token_version=0,
        upload_seq=0,
        preferences={},
    )
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id, data=empty_profile(), revision=0))
    db.add(AuditEvent(user_id=user.id, action="auth.registered", detail={"email": email}))
    db.commit()
    db.refresh(user)
    return _auth_payload(user)


@router.post("/login", response_model=AuthOut)
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = _find_by_email(db, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise api_error(401, "invalid_credentials", "Email or password is incorrect.")
    ensure_profile(db, user)
    db.add(AuditEvent(user_id=user.id, action="auth.login", detail={}))
    db.commit()
    return _auth_payload(user)


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordIn, db: Session = Depends(get_db)):
    user = _find_by_email(db, payload.email)
    token: str | None = None
    if user is not None:
        raw, hashed = generate_reset_token()
        user.reset_token_hash = hashed
        user.reset_expires_at = utcnow() + timedelta(minutes=settings.reset_token_minutes)
        db.add(AuditEvent(user_id=user.id, action="auth.reset_requested", detail={}))
        db.commit()
        token = raw
    return {
        "ok": True,
        "message": "If an account exists for that email, a password reset link has been created.",
        "reset_token": token if settings.expose_reset_token else None,
        "expires_in_minutes": settings.reset_token_minutes,
    }


@router.post("/reset-password", response_model=AuthOut)
def reset_password(payload: ResetPasswordIn, db: Session = Depends(get_db)):
    hashed = hash_reset_token(payload.token or "")
    user = db.query(User).filter(User.reset_token_hash == hashed).first()
    expires = _as_utc(user.reset_expires_at) if user is not None else None
    if user is None or expires is None or expires < utcnow():
        raise api_error(400, "invalid_reset_token", "This reset link is invalid or has expired. Request a new one.")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(user.token_version or 0) + 1
    user.reset_token_hash = None
    user.reset_expires_at = None
    db.add(AuditEvent(user_id=user.id, action="auth.password_reset", detail={}))
    db.commit()
    db.refresh(user)
    return _auth_payload(user)


@router.post("/change-password", response_model=AuthOut)
def change_password(payload: ChangePasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise api_error(422, "invalid_current_password", "Your current password is incorrect.")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = int(user.token_version or 0) + 1
    db.add(AuditEvent(user_id=user.id, action="auth.password_changed", detail={}))
    db.commit()
    db.refresh(user)
    return _auth_payload(user)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user}


@router.post("/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.token_version = int(user.token_version or 0) + 1
    db.add(AuditEvent(user_id=user.id, action="auth.logout", detail={}))
    db.commit()
    return {"ok": True}
