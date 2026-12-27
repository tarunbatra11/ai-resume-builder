from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from ..config import settings
from ..models import AuditEvent, GeneratedResume, JobDescription, User, utcnow
from .job_analysis import (
    RULE_VERSION,
    _guess_employer,
    _guess_title,
    analyze_job_text,
    fetch_job_from_url,
    job_text_hash,
    normalize_user_requirements,
)
from .textutil import iso, norm_ws

MIN_JOB_TEXT_CHARS = 40


class JobError(Exception):
    def __init__(self, message: str, *, status_code: int = 422, code: str = "job_error", extra: dict | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.extra = extra or {}


def job_snapshot_from_row(job: JobDescription) -> dict:
    reqs = copy.deepcopy(job.requirements or [])
    meta = copy.deepcopy(job.analysis_meta or {})
    return {
        "job_id": job.id,
        "title": job.title or meta.get("title_guess") or "",
        "employer": job.employer or meta.get("employer_guess") or "",
        "source_url": job.source_url or "",
        "raw_text": job.raw_text or "",
        "requirements": reqs,
        "fetch_status": job.fetch_status or "pasted",
        "rule_version": meta.get("rule_version") or RULE_VERSION,
        "requirement_meta": {k: meta.get(k) for k in ("title_guess", "employer_guess", "requirement_count", "required_count", "preferred_count", "saw_known_heading", "note")},
        "job_hash": job_text_hash(job.raw_text or "", reqs),
        "analyzed": bool(reqs),
    }


def job_to_dict(job: JobDescription, *, include_text: bool = True) -> dict:
    meta = job.analysis_meta or {}
    return {
        "id": job.id,
        "title": job.title,
        "employer": job.employer,
        "source_url": job.source_url,
        "fetch_status": job.fetch_status,
        "fetch_error": job.fetch_error,
        "raw_text": job.raw_text if include_text else None,
        "requirements": job.requirements or [],
        "analysis_meta": meta,
        "requirement_count": len(job.requirements or []),
        "required_count": sum(1 for r in (job.requirements or []) if r.get("priority") == "required"),
        "preferred_count": sum(1 for r in (job.requirements or []) if r.get("priority") == "preferred"),
        "job_hash": job_text_hash(job.raw_text or "", job.requirements or []),
        "rule_version": meta.get("rule_version") or RULE_VERSION,
        "created_at": iso(job.created_at),
        "updated_at": iso(job.updated_at),
        "fetched": job.fetch_status == "fetched",
        "failed": job.fetch_status == "fetch_failed",
        "has_requirements": bool(job.requirements),
        "can_paste": job.fetch_status == "fetch_failed" or not (job.raw_text or "").strip(),
    }


def _apply_analysis(job: JobDescription, raw_text: str, *, title: str | None = None, employer: str | None = None, mode: str = "pasted", source_url: str | None = None, fetch_error: str | None = None) -> None:
    analysis = analyze_job_text(raw_text, title_hint=norm_ws(title or ""), employer_hint=norm_ws(employer or ""))
    meta = dict(analysis.get("meta") or {})
    meta["analyzed_at"] = iso(utcnow())
    meta["rule_version"] = RULE_VERSION
    meta["raw_chars"] = len(raw_text or "")
    job.raw_text = raw_text or ""
    job.requirements = analysis["requirements"]
    job.analysis_meta = meta
    job.title = norm_ws(title or "") or meta.get("title_guess") or _guess_title(raw_text or "") or job.title or ""
    job.employer = norm_ws(employer or "") or meta.get("employer_guess") or _guess_employer(raw_text or "") or job.employer or ""
    job.fetch_status = mode
    job.fetch_error = fetch_error
    if source_url is not None:
        job.source_url = source_url
    job.updated_at = utcnow()


def _sync_resume_snapshots(db: Session, job: JobDescription) -> int:
    """Keep resumes generated for this job in sync with corrected requirements/text."""
    updated = 0
    snap = job_snapshot_from_row(job)
    resumes = db.query(GeneratedResume).filter(GeneratedResume.job_id == job.id).all()
    for r in resumes:
        if not isinstance(r.job_snapshot, dict) or not r.job_snapshot:
            continue
        merged = dict(r.job_snapshot)
        for k in ("title", "employer", "source_url", "raw_text", "requirements", "fetch_status", "rule_version", "requirement_meta", "job_hash", "analyzed"):
            merged[k] = copy.deepcopy(snap[k])
        merged["job_id"] = job.id
        r.job_snapshot = merged
        # Correcting a job requirement invalidates the cached Job Match result until reviewed again
        updated += 1
    return updated


def analyze_and_store(
    db: Session,
    user: User,
    *,
    text: str | None = None,
    url: str | None = None,
    job_id: int | None = None,
    title: str | None = None,
    employer: str | None = None,
) -> dict:
    """Fetch/analyse a job posting. URLs that fail to fetch are persisted so the user can paste instead."""
    text = (text or "").strip()
    url = (url or "").strip()
    job: JobDescription | None = None
    if job_id is not None:
        job = db.get(JobDescription, job_id)
        if job is None or job.user_id != user.id:
            raise JobError("Job posting not found.", status_code=404, code="job_not_found")

    if text:
        if len(text) < MIN_JOB_TEXT_CHARS:
            raise JobError("That job description is too short to analyse. Paste the full description including the requirements.", status_code=422, code="job_too_short")
        text = text[: settings.max_job_chars]
        if job is None:
            job = JobDescription(user_id=user.id, source_url=url or None, fetch_status="pasted")
            db.add(job)
            db.flush()
        _apply_analysis(job, text, title=title or (job.title or ""), employer=employer or (job.employer or ""), mode="pasted", source_url=url or job.source_url or None)
        db.add(AuditEvent(user_id=user.id, action="job.analyzed", detail={"job_id": job.id, "mode": "pasted", "requirements": len(job.requirements)}))
        synced = _sync_resume_snapshots(db, job)
        db.commit()
        db.refresh(job)
        return {"ok": True, "error": None, "job": job_to_dict(job), "resumes_updated": synced}

    if url:
        existing_url = job.source_url if job is not None else None
        fetched = fetch_job_from_url(url, timeout=settings.job_fetch_timeout_seconds, max_bytes=settings.job_fetch_max_bytes)
        if fetched.get("ok"):
            if job is None:
                # Reuse an identical previously fetched/failed record for this user & URL
                from sqlalchemy import or_

                final_url = fetched.get("source_url") or url
                job = (
                    db.query(JobDescription)
                    .filter(JobDescription.user_id == user.id, or_(JobDescription.source_url == final_url, JobDescription.source_url == url))
                    .order_by(JobDescription.created_at.desc())
                    .first()
                )
            if job is None:
                job = JobDescription(user_id=user.id)
                db.add(job)
                db.flush()
            raw = fetched.get("raw_text") or ""
            mode = "fetched"
            _apply_analysis(job, raw, title=title or fetched.get("title") or "", employer=employer or fetched.get("employer") or "", mode=mode, source_url=fetched.get("source_url") or url, fetch_error=None)
            if title:
                job.title = norm_ws(title)
            if employer:
                job.employer = norm_ws(employer)
            db.add(AuditEvent(user_id=user.id, action="job.analyzed", detail={"job_id": job.id, "mode": "fetched", "requirements": len(job.requirements)}))
            synced = _sync_resume_snapshots(db, job)
            db.commit()
            db.refresh(job)
            return {"ok": True, "error": None, "job": job_to_dict(job), "resumes_updated": synced}
        # Failure: persist the failed URL
        if job is None:
            job = JobDescription(
                user_id=user.id,
                source_url=fetched.get("source_url") or url,
                fetch_status="fetch_failed",
                fetch_error=fetched.get("error") or "The job page could not be fetched.",
                raw_text="",
                requirements=[],
                analysis_meta={"rule_version": RULE_VERSION, "failed_at": iso(utcnow()), "source_url": fetched.get("source_url") or url},
            )
            db.add(job)
        else:
            job.source_url = fetched.get("source_url") or url
            job.fetch_status = "fetch_failed"
            job.fetch_error = fetched.get("error") or "The job page could not be fetched."
            job.raw_text = ""
            job.requirements = []
            job.analysis_meta = {**(job.analysis_meta or {}), "rule_version": RULE_VERSION, "failed_at": iso(utcnow())}
            job.updated_at = utcnow()
        db.add(AuditEvent(user_id=user.id, action="job.fetch_failed", detail={"job_id": job.id, "url": url}))
        synced = _sync_resume_snapshots(db, job)
        db.commit()
        db.refresh(job)
        return {"ok": False, "error": job.fetch_error, "job": job_to_dict(job), "resumes_updated": synced}

    raise JobError("Provide a job description to paste or a public job posting URL.", status_code=422, code="job_input_required")


def update_requirements(db: Session, user: User, job_id: int, requirements: list[dict]) -> dict:
    job = db.get(JobDescription, job_id)
    if job is None or job.user_id != user.id:
        raise JobError("Job posting not found.", status_code=404, code="job_not_found")
    if not (job.raw_text or "").strip() and not requirements:
        raise JobError("There is no job description to update yet.", status_code=422, code="job_empty")
    normalized = normalize_user_requirements(requirements)
    if not normalized and not (job.raw_text or "").strip():
        raise JobError("Keep at least one requirement or paste the job description.", status_code=422, code="job_no_requirements")
    job.requirements = normalized
    meta = dict(job.analysis_meta or {})
    meta.update({
        "requirement_count": len(normalized),
        "required_count": sum(1 for r in normalized if r.get("priority") == "required"),
        "preferred_count": sum(1 for r in normalized if r.get("priority") == "preferred"),
        "user_edited_at": iso(utcnow()),
        "rule_version": RULE_VERSION,
    })
    job.analysis_meta = meta
    if job.fetch_status == "fetch_failed":
        job.fetch_status = "pasted"
        job.fetch_error = None
    job.updated_at = utcnow()
    db.add(AuditEvent(user_id=user.id, action="job.requirements_updated", detail={"job_id": job.id, "requirements": len(normalized)}))
    synced = _sync_resume_snapshots(db, job)
    db.commit()
    db.refresh(job)
    return {"job": job_to_dict(job), "resumes_updated": synced}


def get_job(db: Session, user: User, job_id: int) -> JobDescription | None:
    job = db.get(JobDescription, job_id)
    if job is None or job.user_id != user.id:
        return None
    return job


def snapshot_for_job_id(db: Session, user: User, job_id: int) -> tuple[dict, JobDescription]:
    job = get_job(db, user, job_id)
    if job is None:
        raise JobError("Job posting not found.", status_code=404, code="job_not_found")
    if not (job.requirements or []) and (job.raw_text or "").strip():
        # Re-analyse text that has not been analysed yet
        _apply_analysis(job, job.raw_text, title=job.title, employer=job.employer, mode=job.fetch_status if job.fetch_status != "fetch_failed" else "pasted")
        db.commit()
        db.refresh(job)
    if not (job.requirements or []):
        if job.fetch_status == "fetch_failed":
            raise JobError(
                job.fetch_error or "The job posting could not be fetched. Paste the job description instead.",
                status_code=422, code="job_fetch_failed", extra={"job": job_to_dict(job)},
            )
        raise JobError("No clear requirements could be identified in this posting. Paste a fuller description or add requirements manually.", status_code=422, code="job_no_requirements", extra={"job": job_to_dict(job)})
    return job_snapshot_from_row(job), job


def resolve_job_for_generation(db: Session, user: User, *, kind: str, job_id: int | None, job_text: str | None, job_url: str | None, title: str | None = None, employer: str | None = None) -> tuple[dict | None, JobDescription | None]:
    if kind != "tailored":
        return None, None
    if job_id is not None:
        return snapshot_for_job_id(db, user, job_id)
    if (job_text or "").strip():
        res = analyze_and_store(db, user, text=job_text, url=job_url, title=title, employer=employer)
        job = db.get(JobDescription, res["job"]["id"])
        if job is None or not job.requirements:
            raise JobError("No clear requirements could be identified in this posting. Paste a fuller description.", status_code=422, code="job_no_requirements", extra={"job": res.get("job")})
        return job_snapshot_from_row(job), job
    if (job_url or "").strip():
        res = analyze_and_store(db, user, url=job_url, title=title, employer=employer)
        job = db.get(JobDescription, res["job"]["id"])
        if not res.get("ok"):
            raise JobError(res.get("error") or "The job posting could not be fetched. Paste the job description instead.", status_code=422, code="job_fetch_failed", extra={"job": res.get("job")})
        if job is None or not job.requirements:
            raise JobError("No clear requirements could be identified in this posting. Paste a fuller description.", status_code=422, code="job_no_requirements", extra={"job": res.get("job")})
        return job_snapshot_from_row(job), job
    raise JobError("A tailored resume needs a job posting: paste the job description or provide a public URL.", status_code=422, code="job_input_required")
