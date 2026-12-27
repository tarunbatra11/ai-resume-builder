from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from ..models import AuditEvent, GeneratedResume, Profile, Upload, User, new_id, utcnow
from . import scoring
from .content import (
    TEMPLATES,
    content_text,
    draft_skill_names,
    entry_display_line,
    get_section,
    iter_bullets,
    iter_sections,
    resolve_template,
    template_info,
    used_evidence_refs,
)
from .export import analyze_layout
from .generator import (
    HEADINGS,
    SECTION_IDS,
    build_resume_content,
    education_entry,
    experience_entry,
    project_entry,
    public_content,
    regenerate_section_in_content,
    resume_display_name,
    section_order,
)
from .job_analysis import evaluate_requirements, total_experience_months
from .job_service import job_snapshot_from_row
from .merge import degree_level
from .profile_extract import extract_profile
from .profile_store import (
    ensure_profile_shape,
    manual_ref,
    new_achievement,
    new_additional_item,
    new_certification,
    new_education,
    new_experience,
    new_project,
    profile_has_usable_content,
)
from .textutil import canonical_skill, iso, norm, norm_ws, skill_display_name, word_in

SECTION_HEADINGS = HEADINGS


class ResumeError(Exception):
    def __init__(self, message: str, *, status_code: int = 422, code: str = "resume_error", extra: dict | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.extra = extra or {}


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def resume_to_dict(resume: GeneratedResume, *, include_content: bool = True, include_versions: bool = False, include_chat: bool = False) -> dict:
    snap = resume.job_snapshot or None
    job_meta = None
    if snap:
        job_meta = {
            "id": snap.get("job_id"),
            "title": snap.get("title") or resume.job_title or "",
            "employer": snap.get("employer") or resume.company or "",
            "source_url": snap.get("source_url") or "",
            "fetch_status": snap.get("fetch_status") or "pasted",
            "requirement_count": len(snap.get("requirements") or []),
            "required_count": sum(1 for r in (snap.get("requirements") or []) if r.get("priority") == "required"),
            "preferred_count": sum(1 for r in (snap.get("requirements") or []) if r.get("priority") == "preferred"),
            "job_hash": snap.get("job_hash") or "",
        }
    data = {
        "id": resume.id,
        "display_name": resume.display_name,
        "kind": resume.kind,
        "template": resume.template or (resume.content or {}).get("template") or "classic",
        "template_info": template_info(resume.template),
        "format_options": resume.format_options or {},
        "job_id": resume.job_id,
        "job_title": resume.job_title or (snap.get("title") if snap else "") or "",
        "company": resume.company or (snap.get("employer") if snap else "") or "",
        "job": job_meta,
        "parent_id": resume.parent_id,
        "source_upload_id": resume.source_upload_id,
        "profile_revision": resume.profile_revision,
        "selection": resume.selection or {"include": [], "exclude": []},
        "draft_only_facts": resume.draft_only_facts or [],
        "dismissed_suggestions": resume.dismissed_suggestions or [],
        "revision": int(resume.revision or 1),
        "can_undo": bool(resume.undo_stack),
        "can_redo": bool(resume.redo_stack),
        "undo_depth": len(resume.undo_stack or []),
        "redo_depth": len(resume.redo_stack or []),
        "versions_count": len(resume.versions or []),
        "chat_count": len(resume.chat or []),
        "created_at": iso(resume.created_at),
        "updated_at": iso(resume.updated_at),
        "evidence_used": resume.evidence_used or [],
        "has_job": bool(snap and (snap.get("requirements") is not None)),
    }
    if include_content:
        content = copy.deepcopy(resume.content or {})
        content["template"] = resume.template or content.get("template") or "classic"
        data["content"] = content
        data["text_preview"] = content_text(content)[:4000]
    if include_versions:
        data["versions"] = [
            {"id": v.get("id"), "label": v.get("label"), "revision": v.get("revision"), "at": v.get("at"), "template": v.get("template")}
            for v in (resume.versions or [])
        ]
    if include_chat:
        data["chat"] = resume.chat or []
    return data


# ---------------------------------------------------------------------------
# Versions / undo / redo
# ---------------------------------------------------------------------------


def _snapshot_state(resume: GeneratedResume) -> dict:
    return {
        "content": copy.deepcopy(resume.content or {}),
        "template": resume.template,
        "format_options": copy.deepcopy(resume.format_options or {}),
        "revision": int(resume.revision or 1),
    }


def _restore_state(resume: GeneratedResume, state: dict) -> None:
    content = copy.deepcopy(state.get("content") or {})
    template = resolve_template(state.get("template") or content.get("template"))
    content["template"] = template
    resume.content = content
    resume.template = template
    resume.format_options = copy.deepcopy(state.get("format_options") or {})
    resume.evidence_used = used_evidence_refs(content)
    resume.revision = int(resume.revision or 1) + 1
    resume.updated_at = utcnow()


def _append_version(resume: GeneratedResume, label: str) -> None:
    versions = list(resume.versions or [])
    versions.append({
        "id": new_id("ver_"),
        "label": label,
        "revision": int(resume.revision or 1),
        "at": iso(utcnow()),
        "template": resume.template,
        "format_options": copy.deepcopy(resume.format_options or {}),
        "content": copy.deepcopy(resume.content or {}),
    })
    resume.versions = versions[-40:]


def _push_undo(resume: GeneratedResume, description: str) -> None:
    stack = list(resume.undo_stack or [])
    state = _snapshot_state(resume)
    state["description"] = description
    state["at"] = iso(utcnow())
    stack.append(state)
    resume.undo_stack = stack[-60:]
    resume.redo_stack = []


def apply_content_change(resume: GeneratedResume, new_content: dict, description: str, *, template: str | None = None, format_options: dict | None = None, label: str | None = None) -> None:
    _push_undo(resume, description)
    content = copy.deepcopy(new_content or {})
    if template is not None:
        template = resolve_template(template)
        resume.template = template
        content["template"] = template
    elif content.get("template"):
        resume.template = resolve_template(content.get("template"))
        content["template"] = resume.template
    if format_options is not None:
        resume.format_options = copy.deepcopy(format_options)
    resume.content = content
    resume.evidence_used = used_evidence_refs(content)
    resume.revision = int(resume.revision or 1) + 1
    resume.updated_at = utcnow()
    _append_version(resume, label or description)


def undo_resume(db: Session, resume: GeneratedResume) -> bool:
    stack = list(resume.undo_stack or [])
    if not stack:
        return False
    state = stack.pop()
    description = state.get("description") or "Change"
    current = _snapshot_state(resume)
    current["description"] = description
    current["at"] = iso(utcnow())
    redo = list(resume.redo_stack or [])
    redo.append(current)
    resume.redo_stack = redo[-60:]
    resume.undo_stack = stack
    _restore_state(resume, state)
    _append_version(resume, f"Undo: {description}")
    db.add(AuditEvent(user_id=resume.user_id, action="resume.undo", detail={"resume_id": resume.id, "description": description}))
    db.commit()
    db.refresh(resume)
    return True


def redo_resume(db: Session, resume: GeneratedResume) -> bool:
    stack = list(resume.redo_stack or [])
    if not stack:
        return False
    state = stack.pop()
    description = state.get("description") or "Change"
    current = _snapshot_state(resume)
    current["description"] = description
    current["at"] = iso(utcnow())
    undo = list(resume.undo_stack or [])
    undo.append(current)
    resume.undo_stack = undo[-60:]
    resume.redo_stack = stack
    _restore_state(resume, state)
    _append_version(resume, f"Redo: {description}")
    db.add(AuditEvent(user_id=resume.user_id, action="resume.redo", detail={"resume_id": resume.id, "description": description}))
    db.commit()
    db.refresh(resume)
    return True


def restore_version(db: Session, resume: GeneratedResume, version_id: str) -> bool:
    version = next((v for v in (resume.versions or []) if v.get("id") == version_id), None)
    if version is None:
        return False
    label = version.get("label") or "earlier version"
    _push_undo(resume, f"Restore version: {label}")
    resume.content = copy.deepcopy(version.get("content") or {})
    resume.template = resolve_template(version.get("template") or (resume.content or {}).get("template"))
    resume.content["template"] = resume.template
    resume.format_options = copy.deepcopy(version.get("format_options") or {})
    resume.evidence_used = used_evidence_refs(resume.content)
    resume.revision = int(resume.revision or 1) + 1
    resume.updated_at = utcnow()
    _append_version(resume, f"Restored: {label}")
    db.add(AuditEvent(user_id=resume.user_id, action="resume.version_restored", detail={"resume_id": resume.id, "version_id": version_id}))
    db.commit()
    db.refresh(resume)
    return True


# ---------------------------------------------------------------------------
# Pure profile entry builders (used when selection includes items missing from the draft)
# ---------------------------------------------------------------------------


def _profile_entry(content_section_id: str, entry: dict, profile: dict, resume: GeneratedResume | None = None) -> dict | None:
    p = ensure_profile_shape(profile)
    if content_section_id == "sec_experience":
        return experience_entry(entry)
    if content_section_id == "sec_projects":
        return project_entry(entry)
    if content_section_id == "sec_education":
        return education_entry(entry)
    if content_section_id == "sec_certifications":
        return {
            "id": entry["id"], "profile_id": entry["id"], "name": entry.get("name", ""), "issuer": entry.get("issuer", ""),
            "dates": "", "url": entry.get("credential_url", ""), "evidence": [f"certification:{entry['id']}"], "hidden": False,
        }
    if content_section_id == "sec_achievements":
        name = norm_ws(entry.get("name", ""))
        desc = norm_ws(entry.get("description", ""))
        text = f"{name}: {desc}" if name and desc else (name or desc)
        return {"id": entry["id"], "profile_id": entry["id"], "name": name, "text": text, "evidence": [f"achievement:{entry['id']}"], "hidden": False}
    return None


def _section_skeleton(section_id: str) -> dict | None:
    mapping = {
        "sec_summary": ("summary", "sec_summary"),
        "sec_experience": ("experience", "sec_experience"),
        "sec_projects": ("projects", "sec_projects"),
        "sec_education": ("education", "sec_education"),
        "sec_skills": ("skills", "sec_skills"),
        "sec_certifications": ("certifications", "sec_certifications"),
        "sec_achievements": ("achievements", "sec_achievements"),
        "sec_additional": ("additional", "sec_additional"),
    }
    if section_id not in mapping:
        return None
    st, sid = mapping[section_id]
    base = {"id": sid, "type": st, "heading": HEADINGS.get(st, st.title()), "hidden": False}
    if st == "summary":
        base.update({"text": "", "evidence": []})
    elif st == "skills":
        base.update({"items": []})
    else:
        base.update({"entries": []})
    return base


def ensure_section(content: dict, section_id: str) -> dict:
    existing = get_section(content, section_id)
    if existing is not None:
        return existing
    skel = _section_skeleton(section_id)
    if skel is None:
        raise ResumeError(f"Unknown section: {section_id}", status_code=422)
    sections = content.setdefault("sections", [])
    order = section_order(False)
    pos = order.index(section_id) if section_id in order else len(order)
    insert_at = len(sections)
    for i, s in enumerate(sections):
        sid = s.get("id", "")
        if sid in order and order.index(sid) < pos:
            insert_at = i + 1
        elif sid not in order and i < insert_at:
            continue
    sections.insert(min(insert_at, len(sections)), skel)
    return skel


# ---------------------------------------------------------------------------
# Manual edit operations (atomic)
# ---------------------------------------------------------------------------

_EDITABLE_FIELDS = {
    "experience": {"title": 200, "company": 200, "employment_type": 60, "location": 120, "dates": 80, "start_date": 20, "end_date": 20},
    "projects": {"name": 200, "organization": 200, "context": 200, "dates": 80, "link": 400, "start_date": 20, "end_date": 20},
    "education": {"institution": 200, "degree": 200, "field": 160, "dates": 80, "grade": 80, "start_date": 20, "end_date": 20},
    "certifications": {"name": 200, "issuer": 200, "dates": 80, "url": 400},
    "achievements": {"name": 200, "text": 600},
    "additional": {"text": 800, "label": 80},
}
_KNOWN_OPS = {
    "set_summary", "set_heading", "set_section_hidden", "move_section", "edit_entry", "update_entry", "add_entry",
    "delete_entry", "move_entry", "add_bullet", "edit_bullet", "delete_bullet", "move_bullet", "add_skill", "remove_skill",
    "add_project", "set_contact_visibility", "set_contact",
}


def _find_section(content: dict, section_id: str | None) -> dict:
    if not section_id:
        raise ResumeError("A section is required for this change.", status_code=422)
    sec = get_section(content, section_id)
    if sec is None:
        raise ResumeError(f"Section not found: {section_id}", status_code=422)
    return sec


def _find_entry(sec: dict, entry_id: str | None) -> tuple[int, dict]:
    for i, e in enumerate(sec.get("entries") or []):
        if isinstance(e, dict) and entry_id and (e.get("id") == entry_id or e.get("profile_id") == entry_id):
            return i, e
    raise ResumeError(f"Entry not found: {entry_id}", status_code=422)


def _clean_text(v, limit: int) -> str:
    if v is None:
        return ""
    s = str(v).replace("\r\n", "\n").replace("\r", "\n")
    s = norm_ws(s)
    return s[:limit]


def _new_bullet(text: str, evidence: list | None = None) -> dict:
    return {"id": new_id("b_"), "text": _clean_text(text, 600), "evidence": list(evidence or [])}


def apply_ops(content: dict, ops: list[dict], profile: dict, resume: GeneratedResume | None = None) -> tuple[dict, list[str]]:
    """Apply manual edit operations to a copy of resume content. Raises ResumeError on invalid ops."""
    c = copy.deepcopy(content or {})
    p = ensure_profile_shape(profile)
    descriptions: list[str] = []
    for raw in ops or []:
        if not isinstance(raw, dict):
            raise ResumeError("Each edit must be an object.", status_code=422)
        op = raw.get("op")
        if op not in _KNOWN_OPS:
            raise ResumeError(f"Unsupported edit: {op}", status_code=422, code="unknown_edit_op")
        if op == "set_summary":
            sec = ensure_section(c, "sec_summary")
            sec["text"] = _clean_text(raw.get("text", ""), 2000)
            sec["hidden"] = bool(sec.get("hidden", False)) and not sec["text"]
            descriptions.append("Edited summary")
        elif op == "set_heading":
            sec = _find_section(c, raw.get("section_id"))
            heading = _clean_text(raw.get("heading", ""), 80)
            if not heading:
                raise ResumeError("A section heading cannot be empty.", status_code=422)
            sec["heading"] = heading
            descriptions.append(f"Renamed section to {heading}")
        elif op == "set_section_hidden":
            sec = _find_section(c, raw.get("section_id"))
            sec["hidden"] = bool(raw.get("hidden", False))
            descriptions.append(("Hid" if sec["hidden"] else "Showed") + f" section {sec.get('heading')}")
        elif op == "move_section":
            sec = _find_section(c, raw.get("section_id"))
            sections = c.setdefault("sections", [])
            idx = next((i for i, s in enumerate(sections) if s is sec), None)
            if idx is None:
                continue
            target = raw.get("position")
            if isinstance(target, str):
                if target == "top":
                    target = 0
                elif target == "bottom":
                    target = len(sections) - 1
                else:
                    try:
                        target = int(target)
                    except ValueError:
                        target = idx
            try:
                target = int(target) if target is not None else idx
            except (TypeError, ValueError):
                target = idx
            target = max(0, min(len(sections) - 1, target))
            item = sections.pop(idx)
            sections.insert(target, item)
            descriptions.append(f"Moved section {item.get('heading')}")
        elif op in ("edit_entry", "update_entry"):
            sec = _find_section(c, raw.get("section_id"))
            _, entry = _find_entry(sec, raw.get("entry_id"))
            patch = raw.get("patch") if op == "update_entry" else {k: v for k, v in raw.items() if k not in ("op", "section_id", "entry_id")}
            if op == "update_entry" and not isinstance(patch, dict):
                raise ResumeError("patch must be an object", status_code=422)
            allowed = _EDITABLE_FIELDS.get(sec.get("type"), {})
            changed = False
            for k, v in (patch or {}).items():
                if k not in allowed:
                    raise ResumeError(f"Field '{k}' cannot be edited here.", status_code=422)
                if k == "text" and sec.get("type") == "achievements":
                    entry["text"] = _clean_text(v, allowed[k])
                else:
                    entry[k] = _clean_text(v, allowed[k])
                changed = True
            if changed:
                descriptions.append("Edited an entry")
        elif op == "add_entry":
            sec_id = raw.get("section_id")
            sec = get_section(c, sec_id) or ensure_section(c, sec_id or "")
            if sec.get("type") not in _EDITABLE_FIELDS:
                raise ResumeError("Entries cannot be added to this section.", status_code=422)
            data = raw.get("entry") if isinstance(raw.get("entry"), dict) else {k: v for k, v in raw.items() if k not in ("op", "section_id")}
            allowed = _EDITABLE_FIELDS.get(sec.get("type"), {})
            new_entry: dict = {"id": new_id("ent_"), "profile_id": None, "hidden": False, "evidence": []}
            if sec.get("type") in ("experience", "projects"):
                new_entry.update({"bullets": [], "tools": []})
            if sec.get("type") == "education":
                new_entry.update({"details": []})
            if sec.get("type") == "additional":
                new_entry.update({"items": []})
            for k, v in (data or {}).items():
                if k in allowed:
                    new_entry[k] = _clean_text(v, allowed[k])
            for b in (data or {}).get("bullets") or []:
                if isinstance(b, dict) and norm_ws(b.get("text", "")):
                    new_entry.setdefault("bullets", []).append(_new_bullet(b["text"], b.get("evidence")))
            if sec.get("type") == "achievements" and not new_entry.get("text") and new_entry.get("name"):
                new_entry["text"] = new_entry["name"]
            if not any(norm_ws(str(new_entry.get(k, ""))) for k in allowed) and not new_entry.get("bullets"):
                raise ResumeError("The new entry is empty.", status_code=422)
            sec.setdefault("entries", []).append(new_entry)
            sec["hidden"] = False
            descriptions.append(f"Added entry to {sec.get('heading')}")
        elif op == "delete_entry":
            sec = _find_section(c, raw.get("section_id"))
            idx, entry = _find_entry(sec, raw.get("entry_id"))
            sec["entries"].pop(idx)
            descriptions.append(f"Removed an entry from {sec.get('heading')}")
        elif op == "move_entry":
            sec = _find_section(c, raw.get("section_id"))
            idx, _ = _find_entry(sec, raw.get("entry_id"))
            entries = sec.get("entries") or []
            delta = -1 if str(raw.get("direction", "up")).lower() == "up" else 1
            j = idx + delta
            if 0 <= j < len(entries):
                entries[idx], entries[j] = entries[j], entries[idx]
                descriptions.append(f"Reordered entries in {sec.get('heading')}")
        elif op == "add_bullet":
            sec = _find_section(c, raw.get("section_id") or "sec_experience")
            _, entry = _find_entry(sec, raw.get("entry_id"))
            text = _clean_text(raw.get("text", ""), 600)
            if not text:
                raise ResumeError("A bullet needs text.", status_code=422)
            bullets = entry.setdefault("bullets", [])
            bullets.append(_new_bullet(text, raw.get("evidence") if isinstance(raw.get("evidence"), list) else []))
            entry["hidden"] = False
            descriptions.append("Added a bullet")
        elif op == "edit_bullet":
            sec = _find_section(c, raw.get("section_id") or "sec_experience")
            _, entry = _find_entry(sec, raw.get("entry_id"))
            bullets = entry.get("bullets") or []
            idx = next((i for i, b in enumerate(bullets) if b.get("id") == raw.get("bullet_id")), None)
            if idx is None:
                raise ResumeError("Bullet not found.", status_code=422)
            text = _clean_text(raw.get("text", ""), 600)
            if not text:
                bullets.pop(idx)
                descriptions.append("Removed an empty bullet")
            else:
                bullets[idx]["text"] = text
                descriptions.append("Edited a bullet")
        elif op == "delete_bullet":
            sec = _find_section(c, raw.get("section_id") or "sec_experience")
            _, entry = _find_entry(sec, raw.get("entry_id"))
            bullets = entry.get("bullets") or []
            idx = next((i for i, b in enumerate(bullets) if b.get("id") == raw.get("bullet_id")), None)
            if idx is not None:
                bullets.pop(idx)
                descriptions.append("Removed a bullet")
        elif op == "move_bullet":
            sec = _find_section(c, raw.get("section_id") or "sec_experience")
            _, entry = _find_entry(sec, raw.get("entry_id"))
            bullets = entry.get("bullets") or []
            idx = next((i for i, b in enumerate(bullets) if b.get("id") == raw.get("bullet_id")), None)
            if idx is not None:
                delta = -1 if str(raw.get("direction", "up")).lower() == "up" else 1
                j = idx + delta
                if 0 <= j < len(bullets):
                    bullets[idx], bullets[j] = bullets[j], bullets[idx]
                    descriptions.append("Reordered bullets")
        elif op == "add_skill":
            sec = ensure_section(c, "sec_skills")
            name = _clean_text(raw.get("skill", raw.get("name", "")), 80)
            if not name:
                raise ResumeError("A skill name is required.", status_code=422)
            if raw.get("require_in_profile"):
                in_profile = any(canonical_skill(s.get("name")) == canonical_skill(name) for s in p.get("skills", []))
                if not in_profile:
                    answer_refs = {str(e) for e in (raw.get("evidence") or []) if isinstance(e, str) and str(e).startswith("answer:")}
                    attested = bool(answer_refs) and any(
                        isinstance(f, dict) and f"answer:{f.get('id')}" in answer_refs
                        for f in ((getattr(resume, "draft_only_facts", None) or []) if resume is not None else [])
                    )
                    if not attested:
                        raise ResumeError(f"'{name}' is not documented in your profile. Add it to your profile before putting it on a resume.", status_code=422, code="skill_not_in_profile")
            items = sec.setdefault("items", [])
            existing = {canonical_skill(i) or norm(i) for i in items if isinstance(i, str)}
            if (canonical_skill(name) or norm(name)) in existing:
                raise ResumeError(f"'{name}' is already in the Skills section.", status_code=422, code="skill_already_present")
            items.append(name)
            sec["hidden"] = False
            descriptions.append(f"Added skill: {name}")
        elif op == "remove_skill":
            sec = _find_section(c, raw.get("section_id") or "sec_skills")
            target = norm(raw.get("skill", raw.get("name", "")))
            removed = False
            if isinstance(sec.get("items"), list):
                before = len(sec["items"])
                sec["items"] = [i for i in sec["items"] if not (isinstance(i, str) and (norm(i) == target or canonical_skill(i) == canonical_skill(target) and canonical_skill(target)))]
                removed = removed or len(sec["items"]) != before
            for g in sec.get("groups") or []:
                if isinstance(g.get("items"), list):
                    before = len(g["items"])
                    g["items"] = [i for i in g["items"] if not (isinstance(i, str) and norm(i) == target)]
                    removed = removed or len(g["items"]) != before
            if removed:
                descriptions.append(f"Removed skill: {raw.get('skill', raw.get('name', ''))}")
        elif op == "add_project":
            pid = raw.get("project_id")
            pr = next((x for x in p.get("projects", []) if x.get("id") == pid), None)
            if pr is None:
                raise ResumeError("That project is not in your profile.", status_code=422, code="project_not_found")
            sec = get_section(c, "sec_projects") or ensure_section(c, "sec_projects")
            entries = sec.setdefault("entries", [])
            existing = next((e for e in entries if e.get("profile_id") == pid or e.get("id") == pid), None)
            if existing is not None:
                if existing.get("hidden"):
                    existing["hidden"] = False
                    descriptions.append(f"Showed project: {pr.get('name')}")
            else:
                entry = project_entry(pr, bullet_cap=3)
                entries.append(entry)
                sec["hidden"] = False
                descriptions.append(f"Added project: {pr.get('name')}")
        elif op == "set_contact_visibility":
            key = raw.get("key")
            if key not in ("email", "phone", "location", "linkedin", "github", "portfolio", "website"):
                raise ResumeError("Unknown contact field.", status_code=422)
            contact = c.setdefault("contact", {})
            vis = contact.setdefault("visible", {})
            vis[key] = bool(raw.get("visible", True))
            descriptions.append(("Showed" if vis[key] else "Hid") + f" contact field: {key}")
        elif op == "set_contact":
            key = raw.get("key")
            if key not in ("name", "email", "phone", "location", "linkedin", "github", "portfolio", "website"):
                raise ResumeError("Unknown contact field.", status_code=422)
            contact = c.setdefault("contact", {})
            contact[key] = _clean_text(raw.get("value", ""), 200)
            descriptions.append(f"Updated contact field: {key}")
    return c, descriptions


def apply_edit_ops(db: Session, resume: GeneratedResume, profile: dict, ops: list[dict], description: str | None = None) -> tuple[GeneratedResume, list[str]]:
    new_content, descriptions = apply_ops(resume.content or {}, ops, profile, resume)
    if new_content == (resume.content or {}):
        return resume, descriptions
    desc = description or ("; ".join(dict.fromkeys(descriptions)) or "Edited resume")
    apply_content_change(resume, new_content, desc[:160], label=desc[:160])
    resume.updated_at = utcnow()
    db.add(AuditEvent(user_id=resume.user_id, action="resume.edited", detail={"resume_id": resume.id, "description": desc[:160], "ops": len(ops)}))
    db.commit()
    db.refresh(resume)
    return resume, descriptions


# ---------------------------------------------------------------------------
# Creation / generation
# ---------------------------------------------------------------------------


def _normalize_selection(selection: dict | None) -> dict:
    selection = selection or {}
    inc = [str(s) for s in (selection.get("include") or []) if isinstance(s, str)]
    exc = [str(s) for s in (selection.get("exclude") or []) if isinstance(s, str)]
    return {"include": list(dict.fromkeys(inc)), "exclude": list(dict.fromkeys(exc))}


def _evaluate_for(profile_data: dict, job_snapshot: dict | None, extra_facts: list[dict] | None) -> dict | None:
    if not job_snapshot:
        return None
    reqs = [r for r in (job_snapshot.get("requirements") or []) if isinstance(r, dict)]
    if not reqs:
        return None
    return evaluate_requirements(reqs, profile_data, extra_facts=extra_facts)


def _build_for_resume(profile_data: dict, resume: GeneratedResume, *, template: str | None = None) -> dict:
    snap = resume.job_snapshot or None
    reqs = [r for r in (snap.get("requirements") or []) if isinstance(r, dict)] if snap else None
    evaluation = _evaluate_for(profile_data, snap, resume.draft_only_facts)
    kind = "tailored" if snap else "general"
    content = build_resume_content(
        profile_data,
        template=template or resume.template,
        kind=kind,
        requirements=reqs,
        evaluation=evaluation,
        selection=resume.selection or None,
        has_job=bool(snap),
    )
    return public_content(content)


def create_resume(
    db: Session,
    user: User,
    profile: Profile,
    *,
    kind: str = "general",
    job_snapshot: dict | None = None,
    display_name: str | None = None,
    template: str | None = None,
    selection: dict | None = None,
    parent_id: str | None = None,
    record_kind: str | None = None,
    commit: bool = True,
) -> GeneratedResume:
    """Create a generated resume (general, tailored, or regenerated) from the current profile."""
    if kind not in ("general", "tailored"):
        raise ResumeError("Unknown resume kind.", status_code=422)
    if not profile_has_usable_content(profile.data):
        raise ResumeError(
            "Your career profile does not have any usable details yet. Upload a resume or add experience, projects, education or skills first.",
            status_code=422, code="profile_empty",
        )
    if kind == "tailored" and (not job_snapshot or not (job_snapshot.get("requirements") or [])):
        raise ResumeError("A tailored resume needs a job posting with identifiable requirements.", status_code=422, code="job_requirements_missing")
    profile_data = ensure_profile_shape(profile.data)
    reqs = [r for r in (job_snapshot.get("requirements") or []) if isinstance(r, dict)] if job_snapshot else None
    evaluation = _evaluate_for(profile_data, job_snapshot, None)
    template_id = resolve_template(template or "classic")
    content = public_content(build_resume_content(
        profile_data,
        template=template_id,
        kind=kind,
        requirements=reqs,
        evaluation=evaluation,
        selection=selection,
        has_job=bool(job_snapshot),
    ))
    content["template"] = template_id
    name = norm_ws(display_name or "") or resume_display_name(kind, profile_data, job_snapshot)
    resume = GeneratedResume(
        id=new_id("res_"),
        user_id=user.id,
        display_name=name[:300],
        kind=record_kind or kind,
        template=template_id,
        format_options={},
        content=content,
        job_id=(job_snapshot or {}).get("job_id"),
        job_snapshot=copy.deepcopy(job_snapshot) if job_snapshot else None,
        parent_id=parent_id,
        source_upload_id=None,
        company=((job_snapshot or {}).get("employer") or "")[:300],
        job_title=((job_snapshot or {}).get("title") or "")[:300],
        profile_revision=int(profile.revision or 0),
        profile_snapshot=copy.deepcopy(profile_data),
        evidence_used=used_evidence_refs(content),
        selection=_normalize_selection(selection),
        draft_only_facts=[],
        dismissed_suggestions=[],
        revision=1,
        undo_stack=[],
        redo_stack=[],
        versions=[],
        chat=[],
        last_chat_target=None,
    )
    resume.versions = [{
        "id": new_id("ver_"),
        "label": "Regenerated from profile" if record_kind == "regenerated" else ("Generated (tailored)" if kind == "tailored" else "Generated"),
        "revision": 1,
        "at": iso(utcnow()),
        "template": template_id,
        "format_options": {},
        "content": copy.deepcopy(content),
    }]
    db.add(resume)
    db.flush()
    scoring.refresh_scores_after_generation(db, resume, profile)
    db.add(AuditEvent(user_id=user.id, action="resume.generated", detail={"resume_id": resume.id, "kind": resume.kind, "job_id": resume.job_id}))
    db.commit()
    db.refresh(resume)
    return resume


def regenerate_resume(db: Session, user: User, profile: Profile, resume: GeneratedResume, *, template: str | None = None) -> GeneratedResume:
    """Create a new generated resume from the latest profile, keeping the job and selection of the source."""
    snap = copy.deepcopy(resume.job_snapshot or None)
    kind = "tailored" if snap else "general"
    selection = _normalize_selection(resume.selection)
    new_name = resume.display_name + " (regenerated)" if resume.display_name else None
    new_resume = create_resume(
        db, user, profile, kind=kind, job_snapshot=snap, display_name=new_name,
        template=template or resume.template, selection=selection, parent_id=resume.id, record_kind="regenerated",
    )
    return new_resume


def duplicate_resume(db: Session, user: User, profile: Profile | None, resume: GeneratedResume) -> GeneratedResume:
    content = copy.deepcopy(resume.content or {})
    content["template"] = resume.template
    name = (resume.display_name or "Resume") + " (copy)"
    dup = GeneratedResume(
        id=new_id("res_"),
        user_id=user.id,
        display_name=name[:300],
        kind=resume.kind,
        template=resume.template,
        format_options=copy.deepcopy(resume.format_options or {}),
        content=content,
        job_id=resume.job_id,
        job_snapshot=copy.deepcopy(resume.job_snapshot),
        parent_id=resume.id,
        source_upload_id=resume.source_upload_id,
        company=resume.company,
        job_title=resume.job_title,
        profile_revision=int((profile.revision if profile is not None else resume.profile_revision) or 0),
        profile_snapshot=copy.deepcopy((profile.data if profile is not None else resume.profile_snapshot) or {}),
        evidence_used=used_evidence_refs(content),
        selection=_normalize_selection(resume.selection),
        draft_only_facts=copy.deepcopy(resume.draft_only_facts or []),
        dismissed_suggestions=[],
        revision=1,
        undo_stack=[],
        redo_stack=[],
        versions=[],
        chat=[],
        last_chat_target=None,
    )
    dup.versions = [{
        "id": new_id("ver_"), "label": "Duplicated", "revision": 1, "at": iso(utcnow()),
        "template": dup.template, "format_options": copy.deepcopy(dup.format_options or {}), "content": copy.deepcopy(content),
    }]
    db.add(dup)
    db.flush()
    scoring.refresh_scores_after_generation(db, dup, profile)
    db.add(AuditEvent(user_id=user.id, action="resume.duplicated", detail={"resume_id": dup.id, "source_id": resume.id}))
    db.commit()
    db.refresh(dup)
    return dup


def create_upload_copy(db: Session, user: User, upload: Upload) -> GeneratedResume:
    """Copy an uploaded resume into an editable draft (does not change the uploaded original or the profile)."""
    if upload.user_id != user.id:
        raise ResumeError("Upload not found.", status_code=404)
    if upload.status not in ("complete", "partial") or not (upload.extracted_text or "").strip():
        raise ResumeError("This file has no readable text to copy into a draft. Retry the import or upload a readable file.", status_code=422, code="upload_unreadable")
    parsed = extract_profile(upload.extracted_text or "")
    temp_profile = ensure_profile_shape(parsed)
    # The parser stores dates and fields in profile shape; make sure entries have ids
    template_id = "classic"
    content = public_content(build_resume_content(temp_profile, template=template_id, kind="general", has_job=False))
    content["template"] = template_id
    name = (upload.display_name or upload.original_filename or "Uploaded resume")
    name = name.rsplit(".", 1)[0] if "." in name else name
    resume = GeneratedResume(
        id=new_id("res_"),
        user_id=user.id,
        display_name=f"Copy of {name}"[:300],
        kind="upload_copy",
        template=template_id,
        format_options={},
        content=content,
        job_id=None,
        job_snapshot=None,
        parent_id=None,
        source_upload_id=upload.id,
        company="",
        job_title="",
        profile_revision=0,
        profile_snapshot=temp_profile,
        evidence_used=used_evidence_refs(content),
        selection={"include": [], "exclude": []},
        draft_only_facts=[],
        dismissed_suggestions=[],
        revision=1,
        undo_stack=[],
        redo_stack=[],
        versions=[],
        chat=[],
        last_chat_target=None,
    )
    resume.versions = [{
        "id": new_id("ver_"), "label": "Copied from uploaded file", "revision": 1, "at": iso(utcnow()),
        "template": template_id, "format_options": {}, "content": copy.deepcopy(content),
    }]
    db.add(resume)
    db.flush()
    scoring.compute_and_store_quality(db, resume)
    db.add(AuditEvent(user_id=user.id, action="resume.upload_copy", detail={"resume_id": resume.id, "upload_id": upload.id}))
    db.commit()
    db.refresh(resume)
    return resume


# ---------------------------------------------------------------------------
# Listing / search / delete / rename
# ---------------------------------------------------------------------------


def get_resume(db: Session, user: User, resume_id: str) -> GeneratedResume | None:
    resume = db.get(GeneratedResume, resume_id)
    if resume is None or resume.user_id != user.id:
        return None
    return resume


def list_resumes(db: Session, user: User, *, kind: str | None = None, search: str | None = None, sort: str = "updated", order: str = "desc") -> list[GeneratedResume]:
    q = db.query(GeneratedResume).filter(GeneratedResume.user_id == user.id)
    if kind:
        kinds = [k.strip() for k in kind.split(",") if k.strip()]
        if kinds:
            q = q.filter(GeneratedResume.kind.in_(kinds))
    rows = q.all()
    term = norm_ws(search or "").lower()
    if term:
        def matches(r: GeneratedResume) -> bool:
            hay = " ".join([
                r.display_name or "", r.job_title or "", r.company or "", r.kind or "",
                content_text(r.content or {})[:20000] if isinstance(r.content, dict) else "",
                " ".join(str(f.get("answer", "")) for f in (r.draft_only_facts or []) if isinstance(f, dict)),
            ]).lower()
            return all(part in hay for part in term.split())
        rows = [r for r in rows if matches(r)]
    reverse = (order or "desc").lower() != "asc"
    if sort == "name":
        rows.sort(key=lambda r: (r.display_name or "").lower(), reverse=reverse)
    elif sort == "created":
        rows.sort(key=lambda r: (r.created_at or utcnow(), r.id), reverse=reverse)
    else:
        rows.sort(key=lambda r: (r.updated_at or r.created_at or utcnow(), r.id), reverse=reverse)
    return rows


def rename_resume(db: Session, resume: GeneratedResume, display_name: str) -> GeneratedResume:
    name = norm_ws(display_name)
    if not name:
        raise ResumeError("A resume name cannot be empty.", status_code=422)
    resume.display_name = name[:300]
    resume.updated_at = utcnow()
    db.add(AuditEvent(user_id=resume.user_id, action="resume.renamed", detail={"resume_id": resume.id}))
    db.commit()
    db.refresh(resume)
    return resume


def delete_resume(db: Session, resume: GeneratedResume) -> None:
    # Remove export files associated with this resume
    from ..models import ExportRecord
    from pathlib import Path

    exports = db.query(ExportRecord).filter(ExportRecord.resume_id == resume.id, ExportRecord.user_id == resume.user_id).all()
    for ex in exports:
        try:
            if ex.stored_path:
                Path(ex.stored_path).unlink(missing_ok=True)
        except OSError:
            pass
        db.delete(ex)
    scores = db.query(scoring.ScoreRecord).filter(scoring.ScoreRecord.resume_id == resume.id, scoring.ScoreRecord.user_id == resume.user_id).all()
    for s in scores:
        db.delete(s)
    db.add(AuditEvent(user_id=resume.user_id, action="resume.deleted", detail={"resume_id": resume.id, "kind": resume.kind}))
    db.delete(resume)
    db.commit()


# ---------------------------------------------------------------------------
# Template switch
# ---------------------------------------------------------------------------


def set_template(db: Session, resume: GeneratedResume, template: str, options: dict | None = None) -> dict:
    if template not in TEMPLATES:
        raise ResumeError("Unknown template.", status_code=422, code="unknown_template")
    old_template = resume.template
    old_options = copy.deepcopy(resume.format_options or {})
    new_options = copy.deepcopy(old_options)
    if options:
        for k, v in options.items():
            if v is None:
                new_options.pop(k, None)
            else:
                new_options[k] = v
    new_content = copy.deepcopy(resume.content or {})
    new_content["template"] = template
    layout = None
    try:
        layout = analyze_layout(new_content, template, new_options)
    except Exception as exc:  # pragma: no cover - layout analysis must never block a switch
        layout = {"pages": None, "page_limit": 2, "overflow": False, "warning": f"Could not estimate the page count ({exc}).", "error": True}
    name = template_info(template).get("name", template)
    if template == old_template and new_options == old_options:
        return {
            "resume": resume,
            "changed": False,
            "layout": layout,
            "overflow": bool(layout.get("overflow")),
            "warning": layout.get("warning"),
            "message": f"{name} is already selected.",
            "previous": {"template": old_template, "format_options": old_options},
            "can_revert": False,
        }
    apply_content_change(resume, new_content, f"Changed template to {name}", template=template, format_options=new_options, label=f"Changed template to {name}")
    if resume.dismissed_suggestions:
        resume.dismissed_suggestions = [s for s in resume.dismissed_suggestions if not str(s).startswith("q_ats")]
    db.add(AuditEvent(user_id=resume.user_id, action="resume.template_changed", detail={"resume_id": resume.id, "from": old_template, "to": template}))
    db.commit()
    db.refresh(resume)
    message = f"Template changed to {name}. Your text is unchanged."
    if layout.get("overflow"):
        message = layout.get("warning") or f"{name} makes this resume {layout.get('pages')} pages long."
    return {
        "resume": resume,
        "changed": True,
        "layout": layout,
        "overflow": bool(layout.get("overflow")),
        "warning": layout.get("warning") if layout.get("overflow") else None,
        "message": message,
        "previous": {"template": old_template, "format_options": old_options},
        "can_revert": True,
    }


# ---------------------------------------------------------------------------
# Selection (include/exclude profile entries)
# ---------------------------------------------------------------------------


def update_selection(db: Session, resume: GeneratedResume, profile: dict, include: list[str], exclude: list[str]) -> tuple[GeneratedResume, bool]:
    p = ensure_profile_shape(profile)
    content = copy.deepcopy(resume.content or {})
    inc = [str(s) for s in include]
    exc = [str(s) for s in exclude]
    changed = False

    def find_visible(sec: dict, eid: str) -> dict | None:
        for e in sec.get("entries") or []:
            if isinstance(e, dict) and (e.get("profile_id") == eid or e.get("id") == eid):
                return e
        return None

    section_for_kind = {
        "experience": ("sec_experience", "experience"),
        "project": ("sec_projects", "projects"),
        "education": ("sec_education", "education"),
        "certification": ("sec_certifications", "certifications"),
        "achievement": ("sec_achievements", "achievements"),
    }
    profile_collection = {"experience": "experience", "project": "projects", "education": "education", "certification": "certifications", "achievement": "achievements"}

    for ref in exc:
        parts = ref.split(":")
        kind, eid = parts[0], parts[1] if len(parts) > 1 else ""
        if kind == "skill":
            sk = next((s for s in p.get("skills", []) if s.get("id") == eid), None)
            if sk:
                name = sk.get("name", "")
                sec = get_section(content, "sec_skills")
                if sec and isinstance(sec.get("items"), list):
                    before = len(sec["items"])
                    sec["items"] = [i for i in sec["items"] if not (isinstance(i, str) and (norm(i) == norm(name) or canonical_skill(i) == canonical_skill(name)))]
                    if len(sec["items"]) != before:
                        changed = True
            continue
        if kind in section_for_kind:
            sec_id, _ = section_for_kind[kind]
            sec = get_section(content, sec_id)
            entry = find_visible(sec, eid) if sec else None
            if entry is not None and not entry.get("hidden"):
                entry["hidden"] = True
                changed = True
        elif kind == "additional" and len(parts) >= 3:
            sec = get_section(content, "sec_additional")
            if sec:
                for e in sec.get("entries") or []:
                    if e.get("id") == f"add_{parts[1]}" or (e.get("items") and any(norm(str(it)) == norm(eid) for it in e.get("items") or [])):
                        if not e.get("hidden"):
                            e["hidden"] = True
                            changed = True

    for ref in inc:
        parts = ref.split(":")
        kind, eid = parts[0], parts[1] if len(parts) > 1 else ""
        if kind == "skill":
            sk = next((s for s in p.get("skills", []) if s.get("id") == eid), None)
            if sk:
                sec = ensure_section(content, "sec_skills")
                items = sec.setdefault("items", [])
                if not any(isinstance(i, str) and canonical_skill(i) == canonical_skill(sk.get("name")) for i in items):
                    items.append(sk.get("name", ""))
                    changed = True
                    sec["hidden"] = False
            continue
        if kind in section_for_kind:
            sec_id, _ = section_for_kind[kind]
            sec = get_section(content, sec_id)
            existing = find_visible(sec, eid) if sec else None
            if existing is not None:
                if existing.get("hidden"):
                    existing["hidden"] = False
                    changed = True
                continue
            src = next((x for x in p.get(profile_collection[kind], []) if x.get("id") == eid), None)
            if src is not None:
                sec = ensure_section(content, sec_id)
                entry = _profile_entry(sec_id, src, p)
                if entry is not None:
                    sec.setdefault("entries", []).append(entry)
                    sec["hidden"] = False
                    changed = True

    if changed:
        apply_content_change(resume, content, "Updated which profile items are included", label="Updated selection")
    resume.selection = _normalize_selection({"include": inc, "exclude": exc})
    resume.updated_at = utcnow()
    db.add(AuditEvent(user_id=resume.user_id, action="resume.selection_updated", detail={"resume_id": resume.id, "include": inc, "exclude": exc, "changed": changed}))
    db.commit()
    db.refresh(resume)
    return resume, changed


# ---------------------------------------------------------------------------
# Draft-only answers
# ---------------------------------------------------------------------------


def answer_question(db: Session, resume: GeneratedResume, profile: Profile, requirement_id: str, answer: str, save_to_profile: bool = False) -> dict:
    snap = resume.job_snapshot or {}
    reqs = snap.get("requirements") or []
    req = next((r for r in reqs if r.get("id") == requirement_id), None)
    if req is None:
        raise ResumeError("That requirement is not part of this resume's job posting.", status_code=404, code="requirement_not_found")
    text = norm_ws(answer)
    if not text:
        raise ResumeError("Write an answer first.", status_code=422, code="empty_answer")
    if len(text) > 4000:
        raise ResumeError("That answer is too long. Keep it under 4000 characters.", status_code=422)
    display = req.get("display") or req.get("text") or "Requirement"
    facts = [f for f in (resume.draft_only_facts or []) if isinstance(f, dict)]
    fact = {
        "id": new_id("ans_"),
        "requirement_id": requirement_id,
        "requirement_display": display,
        "answer": text,
        "created_at": iso(utcnow()),
    }
    facts = [f for f in facts if f.get("requirement_id") != requirement_id]
    facts.append(fact)
    resume.draft_only_facts = facts
    resume.updated_at = utcnow()
    saved_to_profile = None
    if save_to_profile:
        data = ensure_profile_shape(profile.data)
        ach = new_achievement(name=display[:200], description=text, action="", result="", time_period="")
        data["achievements"].append(ach)
        ref = manual_ref(int(profile.user.upload_seq or 0) if getattr(profile, "user", None) is not None else 0)
        data.setdefault("facts", {})[f"achievement.{ach['id']}.description"] = [ref]
        profile.data = data
        profile.revision = int(profile.revision or 0) + 1
        profile.updated_at = utcnow()
        saved_to_profile = {"achievement_id": ach["id"], "name": ach["name"], "description": ach["description"]}
    db.add(AuditEvent(user_id=resume.user_id, action="resume.answered", detail={"resume_id": resume.id, "requirement_id": requirement_id, "saved_to_profile": bool(save_to_profile)}))
    db.commit()
    db.refresh(resume)
    return {"fact": fact, "saved_to_profile": saved_to_profile, "requirement": {"id": requirement_id, "display": display, "priority": req.get("priority", "required")}}


# ---------------------------------------------------------------------------
# Section regeneration & suggestion actions
# ---------------------------------------------------------------------------


def regenerate_section_only(db: Session, resume: GeneratedResume, profile: dict, section_id: str, description: str | None = None) -> GeneratedResume:
    p = ensure_profile_shape(profile)
    snap = resume.job_snapshot or None
    reqs = [r for r in (snap.get("requirements") or []) if isinstance(r, dict)] if snap else None
    evaluation = _evaluate_for(p, snap, resume.draft_only_facts)
    new_content = regenerate_section_in_content(
        resume.content or {}, section_id, p, kind=("tailored" if snap else "general"), requirements=reqs, evaluation=evaluation,
        selection=resume.selection, has_job=bool(snap),
    )
    name = {"sec_summary": "Summary", "sec_experience": "Experience", "sec_projects": "Projects", "sec_education": "Education", "sec_skills": "Skills", "sec_certifications": "Certifications", "sec_achievements": "Achievements", "sec_additional": "Additional Information"}.get(section_id, section_id)
    desc = description or f"Regenerated {name} from profile"
    if new_content != (resume.content or {}):
        apply_content_change(resume, new_content, desc[:160], label=desc[:160])
        resume.updated_at = utcnow()
        db.add(AuditEvent(user_id=resume.user_id, action="resume.section_regenerated", detail={"resume_id": resume.id, "section_id": section_id}))
        db.commit()
        db.refresh(resume)
    return resume


def apply_action(db: Session, resume: GeneratedResume, profile: dict, action: dict | None, description: str = "Applied suggestion") -> tuple[GeneratedResume, bool]:
    """Apply a machine-applicable suggestion action. Returns (resume, applied)."""
    if not isinstance(action, dict):
        return resume, False
    typ = action.get("type") or action.get("action")
    if typ == "set_template":
        tpl = action.get("template")
        if tpl not in TEMPLATES:
            raise ResumeError("Unknown template in suggestion.", status_code=422)
        if tpl == resume.template:
            return resume, False
        set_template(db, resume, tpl)
        return resume, True
    if typ == "regenerate_section":
        sec_id = action.get("section_id")
        if sec_id not in SECTION_IDS:
            raise ResumeError("Unknown section in suggestion.", status_code=422)
        before = copy.deepcopy(resume.content)
        regenerate_section_only(db, resume, profile, sec_id, description=description)
        return resume, resume.content != before
    ops = None
    if typ == "add_bullet":
        ops = [{"op": "add_bullet", "section_id": action.get("section_id", "sec_experience"), "entry_id": action.get("entry_id"), "text": action.get("text", ""), "evidence": [action.get("evidence")] if action.get("evidence") else []}]
    elif typ == "add_skill":
        skill = action.get("skill")
        sec = get_section(resume.content or {}, "sec_skills")
        existing = {canonical_skill(i) for i in (sec or {}).get("items", []) if isinstance(i, str)}
        if canonical_skill(skill) in existing:
            return resume, False
        req_id = action.get("requirement_id")
        answer_fact = next(
            (f for f in (resume.draft_only_facts or []) if isinstance(f, dict) and f.get("requirement_id") == req_id and f.get("answer")),
            None,
        )
        evidence = [f"answer:{answer_fact['id']}"] if answer_fact else []
        ops = [{"op": "add_skill", "skill": skill, "require_in_profile": True, "evidence": evidence}]
    elif typ == "add_project":
        pid = action.get("project_id")
        sec = get_section(resume.content or {}, "sec_projects")
        existing = next((e for e in (sec or {}).get("entries", []) or [] if e.get("profile_id") == pid or e.get("id") == pid), None)
        if existing is not None and not existing.get("hidden"):
            return resume, False
        ops = [{"op": "add_project", "project_id": pid}]
    elif typ == "answer_question":
        raise ResumeError("This suggestion needs an answer from you before it can be applied.", status_code=422, code="needs_answer")
    else:
        return resume, False
    try:
        new_content, descriptions = apply_ops(resume.content or {}, ops, profile, resume)
    except ResumeError as exc:
        if exc.code in ("skill_already_present",):
            return resume, False
        raise
    if new_content == (resume.content or {}):
        return resume, False
    apply_content_change(resume, new_content, description[:160], label=description[:160])
    resume.updated_at = utcnow()
    db.add(AuditEvent(user_id=resume.user_id, action="resume.suggestion_applied", detail={"resume_id": resume.id, "description": description[:160]}))
    db.commit()
    db.refresh(resume)
    return resume, True
