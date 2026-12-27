from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ensure_profile, get_current_user
from ..models import AuditEvent, Upload, User, utcnow
from ..schemas import ConfirmWordsIn, ProfileUpdateIn
from ..services import upload_service
from ..services.profile_store import (
    apply_manual_profile_edit,
    ensure_profile_shape,
    profile_has_usable_content,
    starter_example,
)
from ..services.textutil import iso, norm_ws

router = APIRouter(prefix="/profile", tags=["profile"])


def _profile_payload(db: Session, user: User, profile) -> dict:
    data = ensure_profile_shape(profile.data)
    stats = upload_service.profile_stats(data)
    usable = profile_has_usable_content(data)
    return {
        "profile": data,
        "data": data,
        "revision": int(profile.revision or 0),
        "updated_at": iso(profile.updated_at),
        "stats": stats,
        "has_usable_content": usable,
        "starter_example": None if usable else starter_example(),
        "uploads_count": db.query(Upload).filter(Upload.user_id == user.id).count(),
    }


@router.get("")
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    return _profile_payload(db, user, profile)


@router.put("")
def update_profile(payload: ProfileUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    old = ensure_profile_shape(profile.data)
    new = ensure_profile_shape(payload.data)
    merged = apply_manual_profile_edit(old, new, int(user.upload_seq or 0))
    profile.data = merged
    profile.revision = int(profile.revision or 0) + 1
    profile.updated_at = utcnow()
    db.add(AuditEvent(user_id=user.id, action="profile.updated", detail={"revision": profile.revision}))
    db.commit()
    db.refresh(profile)
    return _profile_payload(db, user, profile)


@router.post("/confirm-words")
def confirm_words(payload: ConfirmWordsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    data = ensure_profile_shape(profile.data)
    words = [norm_ws(w) for w in (payload.words or []) if norm_ws(w)]
    current = [norm_ws(w) for w in (data.get("confirmed_words") or []) if norm_ws(w)]
    seen = {w.lower() for w in current}
    for w in words:
        if w.lower() not in seen:
            current.append(w[:80])
            seen.add(w.lower())
    data["confirmed_words"] = current
    profile.data = data
    profile.revision = int(profile.revision or 0) + 1
    profile.updated_at = utcnow()
    db.add(AuditEvent(user_id=user.id, action="profile.words_confirmed", detail={"count": len(words)}))
    db.commit()
    db.refresh(profile)
    return _profile_payload(db, user, profile)
