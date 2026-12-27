from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import api_error, ensure_profile, get_current_user
from ..models import (
    AuditEvent,
    ExportRecord,
    GeneratedResume,
    JobDescription,
    Profile,
    ScoreRecord,
    Upload,
    User,
)
from ..schemas import DeleteAccountIn, PreferencesIn
from ..security import verify_password
from ..services import ai, export as export_service, upload_service
from ..services.textutil import iso

router = APIRouter(prefix="/settings", tags=["settings"])


def _account(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "created_at": iso(user.created_at)}


@router.get("")
def get_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    return {
        "preferences": user.preferences or {},
        "account": _account(user),
        "profile_revision": int(profile.revision or 0),
        "counts": {
            "resumes": db.query(GeneratedResume).filter(GeneratedResume.user_id == user.id).count(),
            "uploads": db.query(Upload).filter(Upload.user_id == user.id).count(),
            "jobs": db.query(JobDescription).filter(JobDescription.user_id == user.id).count(),
        },
        "privacy": {
            "llm_enabled": ai.llm_enabled(),
            "llm_provider": settings.llm_provider if ai.llm_enabled() else "none",
            "background_imports": bool(settings.background_imports),
            "max_upload_mb": settings.max_upload_mb,
        },
    }


@router.put("")
def update_settings(payload: PreferencesIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prefs = dict(user.preferences or {})
    prefs.update(payload.preferences or {})
    user.preferences = prefs
    db.add(AuditEvent(user_id=user.id, action="settings.updated", detail={"keys": sorted((payload.preferences or {}).keys())[:20]}))
    db.commit()
    db.refresh(user)
    return {"preferences": user.preferences or {}}


@router.post("/delete-account")
def delete_account(payload: DeleteAccountIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.password, user.password_hash):
        raise api_error(422, "invalid_password", "Your password is incorrect. Your account was not deleted.")
    uid = user.id
    shutil.rmtree(upload_service.upload_dir(uid), ignore_errors=True)
    shutil.rmtree(export_service.exports_dir(uid), ignore_errors=True)
    for model in (ExportRecord, ScoreRecord, GeneratedResume, JobDescription, Upload, AuditEvent, Profile):
        db.query(model).filter(model.user_id == uid).delete(synchronize_session=False)
    db.delete(user)
    db.commit()
    return {"ok": True, "message": "Your account and all of its data have been deleted."}
