from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import api_error, ensure_profile, get_current_user
from ..models import AuditEvent, GeneratedResume, User, utcnow
from ..services import resume_service, scoring
from ..services.export import analyze_layout
from ..services.profile_store import ensure_profile_shape
from ..services.resume_service import ResumeError, resume_to_dict

router = APIRouter(prefix="/resumes/{resume_id}", tags=["scores"])


def _owned(db: Session, user: User, resume_id: str) -> GeneratedResume:
    resume = db.get(GeneratedResume, resume_id)
    if resume is None or resume.user_id != user.id:
        raise api_error(404, "resume_not_found", "That resume was not found.")
    return resume


def _full(db: Session, resume: GeneratedResume) -> dict:
    data = resume_to_dict(resume, include_content=True, include_versions=False, include_chat=False)
    data["layout"] = analyze_layout(resume.content or {}, resume.template, resume.format_options or {})
    return data


@router.get("/scores")
def get_scores(resume_id: str, reassess: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    scores = scoring.get_all_scores(db, resume, profile, reassess=reassess)
    return {**scores, "suggestions": scoring.build_suggestions(resume, scores.get("quality"), scores.get("job_match"))}


@router.post("/scores/reassess")
def reassess_scores(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    scores = scoring.get_all_scores(db, resume, profile, reassess=True)
    db.add(AuditEvent(user_id=user.id, action="resume.scores_reassessed", detail={"resume_id": resume.id, "revision": int(resume.revision or 0)}))
    db.commit()
    return {**scores, "suggestions": scoring.build_suggestions(resume, scores.get("quality"), scores.get("job_match"))}


@router.get("/scores/quality")
def get_quality_score(resume_id: str, reassess: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    quality = scoring.get_quality(db, resume, reassess=reassess)
    return {"quality": quality, "suggestions": scoring.build_suggestions(resume, quality, None)}


@router.get("/scores/job-match")
def get_job_match_score(resume_id: str, reassess: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    job_match = scoring.get_job_match(db, resume, profile, reassess=reassess)
    return {"job_match": job_match, "suggestions": scoring.build_suggestions(resume, None, job_match)}


@router.get("/suggestions")
def list_suggestions(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    scores = scoring.get_all_scores(db, resume, profile)
    return {
        "suggestions": scoring.build_suggestions(resume, scores.get("quality"), scores.get("job_match")),
        "any_outdated": scores.get("any_outdated", False),
        "dismissed": resume.dismissed_suggestions or [],
    }


@router.post("/suggestions/{suggestion_id}/dismiss")
def dismiss_suggestion(resume_id: str, suggestion_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    quality = scoring.get_quality(db, resume)
    job_match = scoring.get_job_match(db, resume, profile)
    suggestion = scoring.find_suggestion(resume, quality, job_match, suggestion_id)
    if suggestion is None:
        raise api_error(404, "suggestion_not_found", "That suggestion is no longer available.")
    dismissed = scoring.dismiss_suggestion(resume, suggestion_id)
    resume.updated_at = utcnow()
    db.add(AuditEvent(user_id=user.id, action="resume.suggestion_dismissed", detail={"resume_id": resume.id, "suggestion_id": suggestion_id}))
    db.commit()
    db.refresh(resume)
    return {
        "dismissed": dismissed,
        "suggestions": scoring.build_suggestions(resume, quality, job_match),
    }


@router.post("/suggestions/{suggestion_id}/apply")
def apply_suggestion(resume_id: str, suggestion_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    quality = scoring.get_quality(db, resume)
    job_match = scoring.get_job_match(db, resume, profile)
    suggestion = scoring.find_suggestion(resume, quality, job_match, suggestion_id)
    if suggestion is None:
        raise api_error(404, "suggestion_not_found", "That suggestion is no longer available.")
    action = suggestion.get("action")
    if not isinstance(action, dict):
        if suggestion.get("kind") == "question" or suggestion.get("gap_question"):
            raise api_error(422, "needs_answer", "This gap needs an answer from you — we won't invent experience you don't have.")
        raise api_error(422, "suggestion_not_applicable", "This suggestion can't be applied automatically. Review the resume and edit it directly.")
    try:
        updated, applied = resume_service.apply_action(
            db, resume, ensure_profile_shape(profile.data), action,
            description=suggestion.get("title") or "Applied suggestion",
        )
    except ResumeError as exc:
        if exc.code == "needs_answer":
            raise api_error(422, "needs_answer", exc.message)
        raise
    if not applied:
        raise api_error(422, "suggestion_not_applicable", "That suggestion is already reflected in this resume, or it no longer applies.")
    scoring.dismiss_suggestion(updated, suggestion_id)
    updated.updated_at = utcnow()
    db.commit()
    db.refresh(updated)
    scores = scoring.get_all_scores(db, updated, profile)
    return {
        "applied": True,
        "resume": _full(db, updated),
        "scores": scores,
        "suggestions": scoring.build_suggestions(updated, scores.get("quality"), scores.get("job_match")),
    }
