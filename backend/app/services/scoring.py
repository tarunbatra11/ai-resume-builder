from __future__ import annotations

import copy
import hashlib
import json
from datetime import timezone

from sqlalchemy.orm import Session

from ..models import GeneratedResume, Profile, ScoreRecord, new_id, utcnow
from .job_analysis import (
    RULE_VERSION,
    assess_draft,
    evaluate_requirements,
    job_match_summary_text,
    job_text_hash,
)
from .quality import RULE_VERSION as QUALITY_RULE_VERSION
from .quality import evaluate_quality


# ---------------------------------------------------------------------------
# Cache keys & helpers
# ---------------------------------------------------------------------------


def _hash(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:48]


def quality_cache_key(resume: GeneratedResume) -> str:
    content = resume.content or {}
    return _hash({
        "kind": "quality",
        "resume_id": resume.id,
        "revision": int(resume.revision or 0),
        "template": resume.template or content.get("template") or "classic",
        "rule": QUALITY_RULE_VERSION,
    })


def job_snapshot_for(resume: GeneratedResume) -> dict:
    return copy.deepcopy(resume.job_snapshot or {})


def job_requirements(resume: GeneratedResume) -> list[dict]:
    snap = resume.job_snapshot or {}
    return [r for r in (snap.get("requirements") or []) if isinstance(r, dict)]


def job_match_input_hash(resume: GeneratedResume) -> str:
    snap = resume.job_snapshot or {}
    return _hash({
        "raw_text": job_text_hash(snap.get("raw_text", ""), snap.get("requirements") or []),
        "requirements": snap.get("requirements") or [],
        "answers": resume.draft_only_facts or [],
        "rule": RULE_VERSION,
    })


def _answers_hash(resume: GeneratedResume) -> str:
    return _hash(resume.draft_only_facts or [])


def _iso(dt) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _latest_record(db: Session, resume_id: str, kind: str) -> ScoreRecord | None:
    return (
        db.query(ScoreRecord)
        .filter(ScoreRecord.resume_id == resume_id, ScoreRecord.kind == kind)
        .order_by(ScoreRecord.created_at.desc(), ScoreRecord.id.desc())
        .first()
    )


def _upsert_record(db: Session, *, cache_key: str, user_id: int, resume_id: str, kind: str, rule_version: str, result: dict, document_revision: int, job_hash: str, profile_revision: int) -> ScoreRecord:
    rec = db.query(ScoreRecord).filter(ScoreRecord.cache_key == cache_key).first()
    if rec is None:
        rec = ScoreRecord(cache_key=cache_key, user_id=user_id, resume_id=resume_id, kind=kind, result=result)
        db.add(rec)
    rec.result = result
    rec.rule_version = rule_version
    rec.document_revision = document_revision
    rec.job_hash = job_hash
    rec.profile_revision = profile_revision
    rec.created_at = utcnow()
    db.commit()
    db.refresh(rec)
    return rec


# ---------------------------------------------------------------------------
# Quality score
# ---------------------------------------------------------------------------


def _quality_payload(rec: ScoreRecord, resume: GeneratedResume) -> dict:
    result = copy.deepcopy(rec.result or {})
    current_template = resume.template or (resume.content or {}).get("template") or "classic"
    outdated = int(rec.document_revision or 0) != int(resume.revision or 0) or result.get("template") != current_template
    result.update({
        "kind": "quality",
        "status": result.get("status"),
        "score": result.get("score"),
        "outdated": outdated,
        "outdated_reason": "The resume changed after this review. Press Review again to update the score." if outdated else None,
        "document_revision": int(resume.revision or 0),
        "scored_revision": int(rec.document_revision or 0),
        "scored_at": _iso(rec.created_at),
        "resume_id": resume.id,
    })
    return result


def compute_and_store_quality(db: Session, resume: GeneratedResume) -> ScoreRecord:
    content = copy.deepcopy(resume.content or {})
    template = resume.template or content.get("template") or "classic"
    result = evaluate_quality(content, template)
    result["template"] = template
    result["resume_id"] = resume.id
    rec = _upsert_record(
        db,
        cache_key=quality_cache_key(resume),
        user_id=resume.user_id,
        resume_id=resume.id,
        kind="quality",
        rule_version=QUALITY_RULE_VERSION,
        result=result,
        document_revision=int(resume.revision or 0),
        job_hash="",
        profile_revision=0,
    )
    return rec


def get_quality(db: Session, resume: GeneratedResume, *, reassess: bool = False) -> dict:
    rec = None if reassess else _latest_record(db, resume.id, "quality")
    if rec is None:
        rec = compute_and_store_quality(db, resume)
    return _quality_payload(rec, resume)


# ---------------------------------------------------------------------------
# Job Match
# ---------------------------------------------------------------------------


def _job_match_base_payload(result: dict) -> dict:
    payload = copy.deepcopy(result)
    payload.setdefault("kind", "job_match")
    payload.setdefault("rule_version", RULE_VERSION)
    payload.setdefault("unmet_mandatory", [])
    return payload


def _refresh_shown(payload: dict, resume: GeneratedResume) -> dict:
    out = copy.deepcopy(payload)
    results = out.get("requirements") or []
    if not results:
        out["shown_summary"] = {"supported": 0, "shown": 0, "total": 0, "label": "No supported requirements yet", "summary": "No requirements to check against this draft."}
        return out
    req_by_id = {r["id"]: r for r in job_requirements(resume)}
    fresh_results = copy.deepcopy(results)
    summary = assess_draft(fresh_results, resume.content or {}, req_by_id)
    out["requirements"] = fresh_results
    out["shown_summary"] = summary
    out["shown"] = summary["shown"]
    out["supported"] = summary["supported"]
    return out


def compute_and_store_job_match(db: Session, resume: GeneratedResume, profile: Profile | None) -> ScoreRecord | None:
    snap = resume.job_snapshot or {}
    requirements = [r for r in (snap.get("requirements") or []) if isinstance(r, dict)]
    profile_data = copy.deepcopy((profile.data if profile is not None else resume.profile_snapshot) or {})
    extra_facts = [f for f in (resume.draft_only_facts or []) if isinstance(f, dict)]
    evaluation = evaluate_requirements(requirements, profile_data, extra_facts=extra_facts)
    payload = _job_match_base_payload(evaluation)
    payload = _refresh_shown(payload, resume)
    payload["answers_hash"] = _answers_hash(resume)
    payload["job_title"] = snap.get("title") or ""
    payload["employer"] = snap.get("employer") or ""
    payload["source_url"] = snap.get("source_url") or ""
    rec = _upsert_record(
        db,
        cache_key=job_match_cache_key(resume, profile),
        user_id=resume.user_id,
        resume_id=resume.id,
        kind="job_match",
        rule_version=RULE_VERSION,
        result=payload,
        document_revision=int(resume.revision or 0),
        job_hash=job_match_input_hash(resume),
        profile_revision=int(profile.revision or 0) if profile is not None else int(resume.profile_revision or 0),
    )
    return rec


def job_match_cache_key(resume: GeneratedResume, profile: Profile | None) -> str:
    if profile is not None:
        prof_rev = int(profile.revision or 0)
        prof_hash = _hash(profile.data or {})
    else:
        prof_rev = int(resume.profile_revision or 0)
        prof_hash = _hash(resume.profile_snapshot or {})
    return _hash({
        "kind": "job_match",
        "resume_id": resume.id,
        "job": job_match_input_hash(resume),
        "profile_revision": prof_rev,
        "profile_hash": prof_hash,
        "rule": RULE_VERSION,
    })


def _job_match_payload(rec: ScoreRecord, resume: GeneratedResume, profile: Profile | None) -> dict:
    payload = _refresh_shown(rec.result or {}, resume)
    current_hash = job_match_input_hash(resume)
    current_prof = int(profile.revision or 0) if profile is not None else int(resume.profile_revision or 0)
    outdated = (
        rec.job_hash != current_hash
        or int(rec.profile_revision or 0) != current_prof
        or (payload.get("rule_version") or RULE_VERSION) != RULE_VERSION
    )
    payload.update({
        "outdated": outdated,
        "outdated_reason": (
            "Your profile, the job posting or your answers changed after this score was calculated. Press Review again to update it."
            if outdated else None
        ),
        "profile_revision": current_prof,
        "document_revision": int(resume.revision or 0),
        "scored_at": _iso(rec.created_at),
        "resume_id": resume.id,
        "summary_text": job_match_summary_text(payload.get("score")),
    })
    return payload


def get_job_match(db: Session, resume: GeneratedResume, profile: Profile | None, *, reassess: bool = False) -> dict | None:
    snap = resume.job_snapshot or {}
    has_job = bool(snap.get("requirements") is not None and (snap.get("raw_text") or snap.get("requirements")))
    if not snap or (not has_job and resume.kind != "tailored"):
        return None
    rec = None if reassess else _latest_record(db, resume.id, "job_match")
    if rec is None:
        rec = compute_and_store_job_match(db, resume, profile)
    if rec is None:
        return None
    return _job_match_payload(rec, resume, profile)


def get_all_scores(db: Session, resume: GeneratedResume, profile: Profile | None, *, reassess: bool = False) -> dict:
    quality = get_quality(db, resume, reassess=reassess)
    job_match = get_job_match(db, resume, profile, reassess=reassess)
    return {
        "resume_id": resume.id,
        "resume_revision": int(resume.revision or 0),
        "template": resume.template,
        "quality": quality,
        "job_match": job_match,
        "any_outdated": bool(quality.get("outdated") or (job_match and job_match.get("outdated"))),
        "rule_versions": {"quality": QUALITY_RULE_VERSION, "job_match": RULE_VERSION},
    }


def refresh_scores_after_generation(db: Session, resume: GeneratedResume, profile: Profile | None) -> None:
    """Initial scoring happens when a resume is generated; later edits leave scores marked outdated."""
    compute_and_store_quality(db, resume)
    if resume.job_snapshot:
        compute_and_store_job_match(db, resume, profile)


# ---------------------------------------------------------------------------
# Suggestions (quality checks + job gaps/edits)
# ---------------------------------------------------------------------------


def _quality_suggestions(quality: dict) -> list[dict]:
    out = []
    for s in quality.get("suggestions") or []:
        item = dict(s)
        item.setdefault("source", "quality")
        out.append(item)
    return out


def _job_suggestions(job_match: dict) -> list[dict]:
    out: list[dict] = []
    results = job_match.get("requirements") or []
    # supported-but-not-shown first (concrete edits), then gaps (questions)
    for r in results:
        rid = r.get("id")
        display = r.get("display") or r.get("text") or "Requirement"
        if r.get("supported") and r.get("draft_assessment") in ("missing", "incomplete"):
            out.append({
                "id": f"draft_{rid}",
                "source": "job_match",
                "kind": "draft",
                "requirement_id": rid,
                "title": f"Show {display} in this resume" if r.get("draft_assessment") == "missing" else f"Strengthen {display} in this resume",
                "text": r.get("suggested_edit") or r.get("draft_note") or "This is supported by your profile but not clearly shown in the draft.",
                "severity": "medium",
                "priority": r.get("priority"),
                "action": r.get("suggestion_action"),
                "draft_assessment": r.get("draft_assessment"),
            })
    for r in results:
        if r.get("supported"):
            continue
        rid = r.get("id")
        display = r.get("display") or r.get("text") or "Requirement"
        out.append({
            "id": f"gap_{rid}",
            "source": "job_match",
            "kind": "question",
            "requirement_id": rid,
            "title": f"Gap: {display}",
            "text": r.get("gap_question") or f"Do you have experience with {display}?",
            "gap_question": r.get("gap_question"),
            "severity": "high" if r.get("priority") == "required" else "low",
            "priority": r.get("priority"),
            "status": r.get("status"),
            "action": None,
        })
    return out


def build_suggestions(resume: GeneratedResume, quality: dict | None, job_match: dict | None) -> list[dict]:
    dismissed = set(resume.dismissed_suggestions or [])
    items: list[dict] = []
    if quality:
        items.extend(_quality_suggestions(quality))
    if job_match:
        items.extend(_job_suggestions(job_match))
    return [s for s in items if s.get("id") not in dismissed]


def dismiss_suggestion(resume: GeneratedResume, suggestion_id: str) -> list[str]:
    current = list(resume.dismissed_suggestions or [])
    if suggestion_id not in current:
        current.append(suggestion_id)
    resume.dismissed_suggestions = current
    return current


def find_suggestion(resume: GeneratedResume, quality: dict | None, job_match: dict | None, suggestion_id: str) -> dict | None:
    for s in (_quality_suggestions(quality) if quality else []) + (_job_suggestions(job_match) if job_match else []):
        if s.get("id") == suggestion_id:
            return s
    return None
