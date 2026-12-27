from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import api_error, ensure_profile, get_current_user
from ..models import AuditEvent, GeneratedResume, Upload, User, utcnow
from ..schemas import (
    AnswerIn,
    ChatIn,
    EditIn,
    ExportIn,
    GenerateResumeIn,
    ProposalDecisionIn,
    RegenerateIn,
    RenameIn,
    SectionRegenerateIn,
    SelectionUpdateIn,
    TemplateIn,
)
from ..services import chat, export as export_service, job_service, resume_service, scoring
from ..services.chat_common import pending_proposals
from ..services.content import TEMPLATES, get_section
from ..services.export import analyze_layout
from ..services.generator import SECTION_IDS
from ..services.profile_store import ensure_profile_shape
from ..services.resume_service import ResumeError, resume_to_dict

router = APIRouter(prefix="/resumes", tags=["resumes"])


def _owned(db: Session, user: User, resume_id: str, *, for_update: bool = False) -> GeneratedResume:
    resume = db.get(GeneratedResume, resume_id)
    if resume is None or resume.user_id != user.id:
        raise api_error(404, "resume_not_found", "That resume was not found.")
    return resume


def _full(db: Session, resume: GeneratedResume, *, include_versions: bool = True) -> dict:
    data = resume_to_dict(resume, include_content=True, include_versions=include_versions, include_chat=True)
    data["layout"] = analyze_layout(resume.content or {}, resume.template, resume.format_options or {})
    return data


def _scores(db: Session, resume: GeneratedResume, profile) -> dict:
    return scoring.get_all_scores(db, resume, profile)


def _with_suggestions(db: Session, resume: GeneratedResume, profile) -> dict:
    scores = _scores(db, resume, profile)
    return {**scores, "suggestions": scoring.build_suggestions(resume, scores.get("quality"), scores.get("job_match"))}


def _list_counts(db: Session, user: User) -> dict:
    rows = db.query(GeneratedResume.kind, GeneratedResume.id).filter(GeneratedResume.user_id == user.id).all()
    counts = {"all": len(rows), "general": 0, "tailored": 0, "regenerated": 0, "upload_copy": 0}
    for kind, _rid in rows:
        if kind in counts:
            counts[kind] += 1
    counts["uploads"] = db.query(Upload).filter(Upload.user_id == user.id).count()
    return counts


@router.get("")
def list_resumes(
    kind: str | None = None,
    search: str | None = None,
    sort: str = "updated",
    order: str = "desc",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = ensure_profile(db, user)
    rows = resume_service.list_resumes(db, user, kind=kind, search=search, sort=sort, order=order)
    items = []
    for r in rows:
        item = resume_to_dict(r, include_content=False, include_versions=False, include_chat=False)
        q = scoring.get_quality(db, r)
        jm = scoring.get_job_match(db, r, profile)
        item["scores"] = {
            "quality": {"score": q.get("score"), "status": q.get("status"), "outdated": bool(q.get("outdated")), "label": q.get("label")},
            "job_match": (
                {
                    "score": jm.get("score"),
                    "status": jm.get("status"),
                    "outdated": bool(jm.get("outdated")),
                    "label": jm.get("label"),
                    "summary_text": jm.get("summary_text"),
                }
                if jm
                else None
            ),
        }
        items.append(item)
    return {"resumes": items, "counts": _list_counts(db, user)}


@router.post("", status_code=201)
def create_resume(payload: GenerateResumeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    kind = (payload.kind or "general").strip().lower()
    if kind not in ("general", "tailored"):
        raise api_error(422, "unknown_resume_kind", "Choose a general resume or a tailored resume.")
    snapshot = None
    if kind == "tailored":
        snapshot, _job = job_service.resolve_job_for_generation(
            db, user, kind="tailored", job_id=payload.job_id, job_text=payload.job_text, job_url=payload.job_url,
            title=payload.job_title, employer=payload.employer,
        )
    resume = resume_service.create_resume(
        db, user, profile, kind=kind, job_snapshot=snapshot, display_name=payload.display_name, template=payload.template,
    )
    return {"resume": _full(db, resume), "scores": _scores(db, resume, profile)}


@router.get("/{resume_id}")
def get_resume(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    scores = _scores(db, resume, profile)
    return {
        "resume": _full(db, resume),
        "scores": scores,
        "suggestions": scoring.build_suggestions(resume, scores.get("quality"), scores.get("job_match")),
    }


@router.patch("/{resume_id}")
def rename_resume(resume_id: str, payload: RenameIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    renamed = resume_service.rename_resume(db, resume, payload.display_name)
    return {"resume": resume_to_dict(renamed, include_content=False, include_versions=False, include_chat=False)}


@router.delete("/{resume_id}")
def delete_resume(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    resume_service.delete_resume(db, resume)
    return {"ok": True, "id": resume_id, "counts": _list_counts(db, user)}


@router.post("/{resume_id}/duplicate", status_code=201)
def duplicate_resume(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    dup = resume_service.duplicate_resume(db, user, profile, resume)
    return {"resume": _full(db, dup), "scores": _scores(db, dup, profile), "source_id": resume_id}


@router.post("/{resume_id}/regenerate", status_code=201)
def regenerate_resume(resume_id: str, payload: RegenerateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    new_resume = resume_service.regenerate_resume(db, user, profile, resume, template=payload.template)
    return {"resume": _full(db, new_resume), "scores": _scores(db, new_resume, profile), "source_id": resume_id}


@router.post("/{resume_id}/template")
def switch_template(resume_id: str, payload: TemplateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    result = resume_service.set_template(db, resume, payload.template, payload.options)
    return {
        "resume": _full(db, resume),
        "changed": result["changed"],
        "layout": result["layout"],
        "overflow": result["overflow"],
        "warning": result["warning"],
        "message": result["message"],
        "previous": result["previous"],
        "can_revert": result["can_revert"],
        "scores": _scores(db, resume, profile),
    }


@router.post("/{resume_id}/edit")
def edit_resume(resume_id: str, payload: EditIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    ops = [op.model_dump() for op in payload.ops]
    updated, descriptions = resume_service.apply_edit_ops(db, resume, profile.data, ops, payload.description)
    return {"resume": _full(db, updated), "descriptions": descriptions, "scores": _scores(db, updated, profile)}


@router.post("/{resume_id}/undo")
def undo(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    if not resume_service.undo_resume(db, resume):
        raise api_error(422, "nothing_to_undo", "There is nothing to undo on this resume.")
    return {"resume": _full(db, resume), "scores": _scores(db, resume, profile)}


@router.post("/{resume_id}/redo")
def redo(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    if not resume_service.redo_resume(db, resume):
        raise api_error(422, "nothing_to_redo", "There is nothing to redo on this resume.")
    return {"resume": _full(db, resume), "scores": _scores(db, resume, profile)}


@router.get("/{resume_id}/versions")
def list_versions(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    versions = [
        {"id": v.get("id"), "label": v.get("label"), "revision": v.get("revision"), "at": v.get("at"), "template": v.get("template")}
        for v in (resume.versions or []) if isinstance(v, dict)
    ]
    versions.reverse()
    return {"resume_id": resume.id, "current_revision": int(resume.revision or 1), "versions": versions}


@router.post("/{resume_id}/versions/{version_id}/restore")
def restore_version(resume_id: str, version_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    if not resume_service.restore_version(db, resume, version_id):
        raise api_error(404, "version_not_found", "That version was not found on this resume.")
    return {"resume": _full(db, resume), "scores": _scores(db, resume, profile)}


@router.post("/{resume_id}/selection")
def update_selection(resume_id: str, payload: SelectionUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    updated, changed = resume_service.update_selection(db, resume, profile.data, payload.include, payload.exclude)
    return {"resume": _full(db, updated), "changed": changed, "scores": _scores(db, updated, profile)}


@router.put("/{resume_id}/answers")
def answer_question(resume_id: str, payload: AnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    result = resume_service.answer_question(db, resume, profile, payload.requirement_id, payload.answer, payload.save_to_profile)
    return {"answer": result, "resume": _full(db, resume), "scores": _scores(db, resume, profile)}


@router.post("/{resume_id}/regenerate-section")
def regenerate_section(resume_id: str, payload: SectionRegenerateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    section_id = (payload.section_id or "").strip()
    if section_id not in SECTION_IDS or get_section(resume.content or {}, section_id) is None:
        raise ResumeError("That section is not part of this resume.", status_code=422, code="unknown_section")
    updated = resume_service.regenerate_section_only(db, resume, ensure_profile_shape(profile.data), section_id)
    return {"resume": _full(db, updated), "scores": _scores(db, updated, profile)}


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


@router.get("/{resume_id}/chat")
def get_chat(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    target = resume.last_chat_target if isinstance(resume.last_chat_target, dict) else None
    return {
        "resume_id": resume.id,
        "chat": resume.chat or [],
        "pending_count": len(pending_proposals(resume)),
        "awaiting_project_choice": bool(target and target.get("type") == "project_choice"),
    }


@router.post("/{resume_id}/chat")
def send_chat_message(resume_id: str, payload: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    out = chat.handle_chat(db, resume, profile, payload.message)
    return {**out, "scores": _scores(db, resume, profile)}


@router.post("/{resume_id}/chat/proposals/decide")
def decide_proposals(resume_id: str, payload: ProposalDecisionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    resume = _owned(db, user, resume_id)
    out = chat.decide_proposals(db, resume, profile, payload.edit_ids, accept=payload.accept)
    return {**out, "scores": _scores(db, resume, profile)}


# ---------------------------------------------------------------------------
# Exports (mounted under /resumes/{id} for creation + history)
# ---------------------------------------------------------------------------


@router.post("/{resume_id}/export")
def export_resume(resume_id: str, payload: ExportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    fmt = (payload.format or "pdf").strip().lower()
    if fmt not in ("pdf", "docx"):
        raise api_error(422, "export_invalid_format", "Unsupported export format. Choose PDF or DOCX.")
    template = (payload.template or "").strip() or None
    if template is not None and template not in TEMPLATES:
        raise api_error(422, "unknown_template", "Unknown template.")
    record = export_service.export_resume(db, user, resume, fmt, template, None)
    return {"export": export_service.export_to_dict(record)}


@router.get("/{resume_id}/exports")
def list_exports(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = _owned(db, user, resume_id)
    rows = (
        db.query(export_service.ExportRecord)
        .filter(export_service.ExportRecord.resume_id == resume.id, export_service.ExportRecord.user_id == user.id)
        .order_by(export_service.ExportRecord.created_at.desc(), export_service.ExportRecord.id.desc())
        .limit(40)
        .all()
    )
    return {"exports": [export_service.export_to_dict(e) for e in rows]}
