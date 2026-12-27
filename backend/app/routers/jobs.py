from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import api_error, get_current_user
from ..models import JobDescription, User
from ..schemas import JobAnalyzeIn, JobRequirementsUpdateIn
from ..services import job_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/analyze")
def analyze_job(payload: JobAnalyzeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return job_service.analyze_and_store(
        db, user, text=payload.text, url=payload.url, job_id=payload.job_id, title=payload.title, employer=payload.employer,
    )


@router.get("")
def list_jobs(limit: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    limit = min(max(limit, 1), 100)
    rows = (
        db.query(JobDescription)
        .filter(JobDescription.user_id == user.id)
        .order_by(JobDescription.updated_at.desc(), JobDescription.id.desc())
        .limit(limit)
        .all()
    )
    return {"jobs": [job_service.job_to_dict(j, include_text=False) for j in rows]}


@router.get("/{job_id}")
def get_job(job_id: int, include_text: bool = True, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = job_service.get_job(db, user, job_id)
    if job is None:
        raise api_error(404, "job_not_found", "That job posting was not found.")
    return {"job": job_service.job_to_dict(job, include_text=include_text)}


@router.put("/{job_id}/requirements")
def update_requirements(job_id: int, payload: JobRequirementsUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return job_service.update_requirements(db, user, job_id, payload.requirements)
