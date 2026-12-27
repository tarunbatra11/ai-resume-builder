from __future__ import annotations

import copy
import re

from sqlalchemy.orm import Session

from ..models import AuditEvent, GeneratedResume, Profile, utcnow
from . import ai
from .chat_adding import handle_add, handle_add_skill, handle_regenerate
from .chat_common import (
    CHAT_HISTORY_LIMIT,
    _clean_msg,
    _evaluation,
    _help_text,
    _job_reqs,
    _msg,
    _ops_proposal,
    _profile_context_text,
    _profile_data,
    _regen_proposal,
    _resume_context_text,
    _structure_json,
    _template_names,
    _template_proposal,
    _words_effect,
    pending_proposals,
)
from .chat_intents import (
    is_add,
    is_cancel,
    is_confirm,
    is_help_or_greeting,
    is_move,
    is_out_of_scope,
    is_quantify,
    is_regen,
    is_remove,
    is_shorten,
    is_template_intent,
    looks_like_other_intent,
    handle_move,
    handle_quantify,
    handle_remove,
    handle_shorten,
    handle_template,
    resolve_project_choice,
)
from .content import TEMPLATES, get_section
from .export import analyze_layout
from .generator import SECTION_IDS, content_word_count, regenerate_section_in_content
from .profile_store import ensure_profile_shape
from .resume_service import (
    ResumeError,
    _KNOWN_OPS,
    apply_edit_ops,
    apply_ops,
    regenerate_section_only,
    resume_to_dict,
    set_template,
)
from .textutil import iso, norm_ws


# ---------------------------------------------------------------------------
# Proposal validation & decisions
# ---------------------------------------------------------------------------


def _validate_proposals(resume: GeneratedResume, p: dict, selected: list[dict]) -> None:
    content = copy.deepcopy(resume.content or {})
    snap = resume.job_snapshot or None
    reqs = _job_reqs(resume)
    evaluation = _evaluation(resume, p)
    for prop in selected:
        kind = prop.get("kind") or "ops"
        if kind == "template":
            tpl = prop.get("template")
            if tpl not in TEMPLATES:
                raise ResumeError("A suggested template is no longer available.", status_code=422, code="unknown_template")
            content["template"] = tpl
        elif kind == "regenerate_section":
            sid = prop.get("section_id")
            if sid not in SECTION_IDS or get_section(content, str(sid)) is None:
                raise ResumeError("A suggested section is no longer available.", status_code=422, code="unknown_section")
            content = regenerate_section_in_content(
                content, sid, p, kind=("tailored" if snap else "general"), requirements=reqs,
                evaluation=evaluation, selection=resume.selection, has_job=bool(snap),
            )
        else:
            try:
                content, _ = apply_ops(content, prop.get("ops") or [], p, resume)
            except ResumeError as exc:
                raise ResumeError(
                    f"A suggestion can no longer be applied: {exc.message}",
                    status_code=exc.status_code, code=exc.code,
                )


def _set_status(chat: list[dict], edit_ids: set[str], status: str, *, applied: bool | None = None) -> None:
    now = iso(utcnow())
    for m in chat:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        for prop in m.get("proposals") or []:
            if isinstance(prop, dict) and prop.get("edit_id") in edit_ids:
                prop["status"] = status
                prop["decided_at"] = now
                if applied is not None:
                    prop["applied"] = applied


def _decide_internal(db: Session, resume: GeneratedResume, p: dict, edit_ids: list[str] | None, accept: bool) -> dict:
    chat = copy.deepcopy(resume.chat or [])
    pending: list[dict] = []
    all_ids: set[str] = set()
    for m in chat:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        for prop in m.get("proposals") or []:
            if not isinstance(prop, dict):
                continue
            eid = prop.get("edit_id")
            if eid:
                all_ids.add(eid)
            if prop.get("status", "pending") == "pending":
                pending.append(prop)
    if edit_ids is not None:
        wanted = [str(x) for x in edit_ids]
        if not wanted:
            raise ResumeError("Select at least one suggestion to review.", status_code=422, code="no_pending_proposals")
        missing = [x for x in wanted if x not in all_ids]
        if missing:
            raise ResumeError("Some suggestions were not found.", status_code=404, code="proposal_not_found", extra={"missing": missing})
        selected = [prop for prop in pending if prop.get("edit_id") in set(wanted)]
        if not selected:
            raise ResumeError("Those suggestions have already been decided.", status_code=422, code="proposal_already_decided")
    else:
        selected = pending
        if not selected:
            raise ResumeError("There are no pending suggestions to review.", status_code=422, code="no_pending_proposals")

    selected_ids = {str(prop.get("edit_id")) for prop in selected}
    applied_any = False
    if accept:
        _validate_proposals(resume, p, selected)
        for prop in selected:
            kind = prop.get("kind") or "ops"
            before = copy.deepcopy(resume.content or {})
            tpl_before = resume.template
            if kind == "template":
                tpl = prop.get("template")
                if tpl in TEMPLATES and tpl != resume.template:
                    set_template(db, resume, tpl)
            elif kind == "regenerate_section":
                regenerate_section_only(db, resume, p, str(prop.get("section_id") or ""), description=prop.get("description") or "Rebuilt section from profile")
            else:
                apply_edit_ops(db, resume, p, prop.get("ops") or [], description=prop.get("description") or "Applied suggestion")
            changed = (resume.content or {}) != before or resume.template != tpl_before
            if changed:
                applied_any = True
            # Record whether each proposal made an actual change (chat may have been refreshed by apply helpers)
            chat_now = copy.deepcopy(resume.chat or [])
            for m in chat_now:
                for cprop in (m.get("proposals") or []) if isinstance(m, dict) else []:
                    if isinstance(cprop, dict) and cprop.get("edit_id") == prop.get("edit_id"):
                        cprop["applied"] = bool(changed)
            chat = chat_now
        _set_status(chat, selected_ids, "accepted")
        resume.chat = chat
        resume.updated_at = utcnow()
        db.add(AuditEvent(
            user_id=resume.user_id, action="resume.chat_proposals_accepted",
            detail={"resume_id": resume.id, "edit_ids": sorted(selected_ids), "applied": applied_any},
        ))
        db.commit()
        db.refresh(resume)
        return {"resume": resume, "accepted": sorted(selected_ids), "rejected": [], "applied": applied_any}

    _set_status(chat, selected_ids, "rejected")
    resume.chat = chat
    resume.updated_at = utcnow()
    db.add(AuditEvent(
        user_id=resume.user_id, action="resume.chat_proposals_rejected",
        detail={"resume_id": resume.id, "edit_ids": sorted(selected_ids)},
    ))
    db.commit()
    db.refresh(resume)
    return {"resume": resume, "accepted": [], "rejected": sorted(selected_ids), "applied": False}


def decide_proposals(db: Session, resume: GeneratedResume, profile: Profile, edit_ids: list[str] | None = None, *, accept: bool = True) -> dict:
    """Accept or reject pending chat suggestions. edit_ids=None reviews every pending suggestion."""
    p = _profile_data(profile)
    out = _decide_internal(db, resume, p, edit_ids, accept)
    r = out["resume"]
    return {
        "resume": resume_to_dict(r, include_content=True, include_chat=True),
        "chat": r.chat or [],
        "accepted": out["accepted"],
        "rejected": out["rejected"],
        "applied": out["applied"],
        "pending_count": len(pending_proposals(r)),
    }


def _decision_reply(out: dict, accepted: bool) -> str:
    if accepted:
        n = len(out.get("accepted") or [])
        if out.get("applied"):
            return (
                f"Done — applied {n} suggestion{'s' if n != 1 else ''} to your resume. "
                "Press Review to refresh your scores, and remember you can undo from the editor."
            )
        return "Those suggestions were already reflected in your resume, so nothing needed to change."
    n = len(out.get("rejected") or [])
    return f"Okay, I dismissed {n} suggestion{'s' if n != 1 else ''}. Nothing was changed."


# ---------------------------------------------------------------------------
# Optional LLM fallback (strictly whitelisted ops, read-only dry run)
# ---------------------------------------------------------------------------


def _llm_plan(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str] | None:
    if not ai.llm_enabled():
        return None
    result = ai.plan_chat_edit(
        text,
        resume_text=_resume_context_text(content),
        profile_text=_profile_context_text(p),
        sections_json=_structure_json(content, p),
        templates=_template_names(),
    )
    if not result:
        return None
    work = copy.deepcopy(content)
    proposals: list[dict] = []
    for raw in result.get("proposals") or []:
        if not isinstance(raw, dict):
            continue
        desc = norm_ws(str(raw.get("description") or ""))[:160] or "Suggested edit"
        kind = str(raw.get("kind") or "").strip().lower()
        tpl = raw.get("template") if isinstance(raw.get("template"), str) else None
        sid = raw.get("section_id") if isinstance(raw.get("section_id"), str) else None
        if not kind:
            if raw.get("ops"):
                kind = "ops"
            elif tpl:
                kind = "template"
            elif sid and raw.get("regenerate"):
                kind = "regenerate_section"
        try:
            if kind == "template":
                if tpl not in TEMPLATES or tpl == resume.template:
                    continue
                nc = copy.deepcopy(work)
                nc["template"] = tpl
                try:
                    lay = analyze_layout(nc, tpl, resume.format_options)
                    pages = lay.get("pages")
                    overflow = bool(lay.get("overflow"))
                except Exception:
                    pages, overflow = None, False
                words = content_word_count(content)
                proposals.append(_template_proposal(desc, tpl, effect={"words_before": words, "words_after": words, "word_delta": 0, "pages": pages, "overflow": overflow}))
                work = nc
            elif kind in ("regenerate_section", "regenerate"):
                if sid not in SECTION_IDS or get_section(work, sid) is None:
                    continue
                nc = regenerate_section_in_content(
                    work, sid, p, kind=("tailored" if resume.job_snapshot else "general"), requirements=_job_reqs(resume),
                    evaluation=_evaluation(resume, p), selection=resume.selection, has_job=bool(resume.job_snapshot),
                )
                if nc == work:
                    continue
                proposals.append(_regen_proposal(desc, sid, effect=_words_effect(work, nc)))
                work = nc
            else:
                raw_ops = raw.get("ops")
                if not isinstance(raw_ops, list) or not raw_ops:
                    continue
                clean_ops: list[dict] = []
                ok = True
                for op in raw_ops:
                    if not isinstance(op, dict) or op.get("op") not in _KNOWN_OPS:
                        ok = False
                        break
                    o = dict(op)
                    if o.get("op") == "add_skill":
                        o["require_in_profile"] = True
                    clean_ops.append(o)
                if not ok:
                    continue
                before = copy.deepcopy(work)
                work, _ = apply_ops(work, clean_ops, p, resume)
                if work == before:
                    continue
                proposals.append(_ops_proposal(desc, clean_ops, effect=_words_effect(before, work)))
        except ResumeError:
            continue
        except Exception:
            continue
    reply = norm_ws(result.get("reply") or "")[:2500]
    if not reply and not proposals:
        return None
    if not reply:
        reply = "Here's what I can do based on your profile. Review the suggestion below and accept it if it looks right."
    return reply, proposals[:5], "ai"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def _result(resume: GeneratedResume, user_msg: dict, assistant_msg: dict) -> dict:
    return {
        "resume": resume_to_dict(resume, include_content=True, include_chat=True),
        "messages": [user_msg, assistant_msg],
        "reply": assistant_msg,
        "proposals": assistant_msg.get("proposals") or [],
        "pending_count": len(pending_proposals(resume)),
    }


def _append_and_respond(db: Session, resume: GeneratedResume, user_msg: dict, reply_text: str, proposals: list[dict] | None, intent: str | None) -> dict:
    reply_text = norm_ws(reply_text) or "Done."
    assistant = _msg("assistant", reply_text[:4000], proposals=proposals or [], intent=intent)
    chat = list(resume.chat or [])
    chat.extend([user_msg, assistant])
    resume.chat = chat[-CHAT_HISTORY_LIMIT:]
    resume.updated_at = utcnow()
    db.add(AuditEvent(
        user_id=resume.user_id, action="resume.chat",
        detail={"resume_id": resume.id, "intent": intent, "proposals": len(proposals or [])},
    ))
    db.commit()
    db.refresh(resume)
    return _result(resume, user_msg, assistant)


def handle_chat(db: Session, resume: GeneratedResume, profile: Profile, message: str) -> dict:
    original = norm_ws(message)
    if not original:
        raise ResumeError("Write a message first.", status_code=422, code="empty_message")
    if len(original) > 4000:
        raise ResumeError("That message is too long. Keep it under 4000 characters.", status_code=422, code="message_too_long")
    text = _clean_msg(original)
    p = _profile_data(profile)
    content = resume.content or {}
    user_msg = _msg("user", original[:4000])

    intent: str | None = None
    reply_text = ""
    proposals: list[dict] = []

    # 1. Follow-up to "which project?" question
    target = resume.last_chat_target if isinstance(resume.last_chat_target, dict) else None
    if target and target.get("type") == "project_choice":
        outcome = resolve_project_choice(resume, p, content, text)
        action = outcome.get("action")
        if action == "cancel":
            resume.last_chat_target = None
            intent, reply_text, proposals = "project_choice_cancel", outcome["reply"], []
        elif action == "resolved":
            resume.last_chat_target = None
            intent, reply_text, proposals = "project_choice", outcome["reply"], outcome.get("proposals") or []
        elif action == "unresolved":
            if is_confirm(text) or is_cancel(text) or looks_like_other_intent(text):
                resume.last_chat_target = None
            else:
                intent, reply_text, proposals = "project_choice_clarify", outcome["reply"], []
        else:
            resume.last_chat_target = None

    # 2. Short confirm/cancel of pending suggestions
    if intent is None and pending_proposals(resume) and is_confirm(text):
        out = _decide_internal(db, resume, p, None, True)
        return _append_and_respond(db, resume, user_msg, _decision_reply(out, True), [], "accept_proposals")
    if intent is None and pending_proposals(resume) and is_cancel(text):
        out = _decide_internal(db, resume, p, None, False)
        return _append_and_respond(db, resume, user_msg, _decision_reply(out, False), [], "reject_proposals")

    # 3. Deterministic intents
    if intent is None:
        if is_help_or_greeting(text):
            if re.match(r"^(?:thanks|thank you|thx)\b", text) and not re.match(r"^help\b", text):
                intent, reply_text = "thanks", "You're welcome! Tell me if you'd like anything else adjusted."
            else:
                intent, reply_text = "help", _help_text()
        elif is_shorten(text):
            reply_text, proposals, intent = handle_shorten(resume, p, content, text)
        elif is_quantify(text):
            reply_text, proposals, intent = handle_quantify(resume, content)
        elif is_out_of_scope(text):
            intent = "out_of_scope"
            reply_text = (
                "That's outside what I can do here — I only edit this resume using facts already in your profile, "
                "and I can't write cover letters, recruiter messages or interview answers. Here's what I can do instead:\n\n"
                + _help_text()
            )
        else:
            handled = False
            if is_template_intent(text):
                res = handle_template(resume, content, text)
                if res is not None:
                    reply_text, proposals, intent = res
                    handled = True
            if not handled and is_move(text):
                reply_text, proposals, intent = handle_move(resume, p, content, text)
                handled = True
            if not handled and is_remove(text):
                reply_text, proposals, intent = handle_remove(resume, p, content, text)
                handled = True
            if not handled and is_add(text):
                reply_text, proposals, intent = handle_add(resume, p, content, text)
                handled = True
            if not handled and is_regen(text):
                reply_text, proposals, intent = handle_regenerate(resume, p, content, text)
                handled = True
            if not handled:
                res = _llm_plan(resume, p, content, text)
                if res is not None:
                    reply_text, proposals, intent = res
                else:
                    intent = "help"
                    reply_text = (
                        "I'm not sure how to help with that yet, so I won't guess. Here's what I can do — "
                        "and I never change anything without your approval:\n\n" + _help_text()
                    )

    return _append_and_respond(db, resume, user_msg, reply_text, proposals, intent)
