from __future__ import annotations

import copy
import re

from ..models import GeneratedResume
from .chat_common import (
    SECTION_LABELS,
    _draft_skill_match,
    _draft_skill_set,
    _entry_label_for,
    _evaluation,
    _find_profile_skill,
    _job_reqs,
    _match_entries,
    _match_project,
    _ops_proposal,
    _regen_proposal,
    _snip,
    _word_hit,
    _words_effect,
)
from .chat_intents import _clean_phrase, _mentioned_sections, project_add_plan
from .content import get_section, iter_bullets
from .generator import SECTION_IDS, regenerate_section_in_content
from .resume_service import ResumeError, apply_ops
from .textutil import canonical_skill, clean_bullet, content_words, is_duplicate_text, norm, norm_ws, tokens, word_in

_SKILL_PATTERNS = [
    r"^(?:add|include|put|show|list|insert|append|bring)\s+(?:the\s+)?skills?\s*[:\-]?\s+(.+?)(?:\s+(?:to|in|on|into|under)\s+(?:my\s+|the\s+)?(?:resume|draft|cv|skills?(?:\s+section)?))?$",
    r"^(?:add|include|put|show|list|insert|append)\s+(.+?)\s+(?:to|in|on|into|under)\s+(?:my\s+|the\s+)?skills?(?:\s+section)?$",
    r"^(?:add|include|put|show|list|insert|append)\s+(?:the\s+|my\s+)?(.+?)\s+(?:as\s+a\s+|as\s+an\s+)?skills?(?:\s+section)?(?:\s+(?:to|in|on|into)\s+(?:my\s+|the\s+)?(?:resume|draft|cv))?$",
    r"^(?:add|include|put|show|list|insert|append)\s+(?:the\s+|my\s+)?(.+?)\s+skills?(?:\s+section)?$",
]


# ---------------------------------------------------------------------------
# Adding skills (only skills already documented in the profile)
# ---------------------------------------------------------------------------


def _split_skill_phrase(phrase: str) -> list[str]:
    p = norm_ws(phrase)
    p = re.sub(r"^(?:the|a|an|my)\s+", "", p, flags=re.I)
    p = re.sub(r"\s+(?:as well|too|also|please)$", "", p, flags=re.I)
    parts = re.split(r"\s*(?:,|;|&|\band\b|\bplus\b)\s*", p)
    out: list[str] = []
    for part in parts:
        x = re.sub(r"^(?:the|a|an|my)\s+", "", part.strip(), flags=re.I)
        x = re.sub(r"\s+skills?$", "", x, flags=re.I).strip(" .:-")
        if x:
            out.append(x)
    return out


def handle_add_skill(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    phrase = None
    for pat in _SKILL_PATTERNS:
        m = re.match(pat, text)
        if m:
            phrase = m.group(1)
            break
    if phrase is None or not _split_skill_phrase(phrase):
        prof = [norm_ws(s.get("name")) for s in p.get("skills") or [] if isinstance(s, dict) and s.get("name")]
        draft_set = _draft_skill_set(content)
        avail = [n for n in prof if (canonical_skill(n) or norm(n)) not in draft_set]
        if avail:
            reply = (
                "Which skill should I add? I can only add skills already documented in your profile. "
                f"Skills in your profile that aren't on this resume yet: {', '.join(avail[:12])}. "
                f"Try \"Add {avail[0]} to my skills\"."
            )
        elif prof:
            reply = "All of the skills in your profile are already listed in this resume's Skills section. Add a new skill in your Profile tab first if you need one."
        else:
            reply = "Your profile doesn't list any skills yet, and I only add skills that are documented in your profile. Add it in your Profile tab first, then ask me again."
        return reply, [], "add_skill"

    pieces = _split_skill_phrase(phrase)
    work = copy.deepcopy(content)
    ops: list[dict] = []
    added: list[str] = []
    already: list[str] = []
    unknown: list[str] = []
    for piece in pieces:
        ps = _find_profile_skill(p, piece)
        if ps is None:
            unknown.append(piece)
            continue
        name = norm_ws(ps.get("name") or piece)
        op = {"op": "add_skill", "skill": name, "require_in_profile": True}
        try:
            work, _ = apply_ops(work, [op], p, resume)
        except ResumeError as exc:
            if exc.code == "skill_already_present":
                already.append(name)
            else:
                unknown.append(piece)
            continue
        ops.append(op)
        added.append(name)

    parts: list[str] = []
    proposals: list[dict] = []
    if added:
        label = "skill" if len(added) == 1 else "skills"
        proposals.append(_ops_proposal(f"Add {label}: {', '.join(added)}", ops, effect=_words_effect(content, work)))
        if len(added) == 1:
            parts.append(
                f"I can add {added[0]} to the Skills section — it's already documented in your profile. "
                "Accept the suggestion below to apply it."
            )
        else:
            parts.append(
                f"I can add {', '.join(added)} to the Skills section — they're already documented in your profile. "
                "Accept the suggestion below to apply it."
            )
    if already:
        if len(already) == 1:
            parts.append(f"{already[0]} is already listed in the Skills section.")
        else:
            parts.append(f"{', '.join(already)} are already listed in the Skills section.")
    if unknown:
        if len(unknown) == 1:
            parts.append(
                f"I can't add {unknown[0]} because it isn't documented in your profile, and I won't add skills you haven't listed. "
                "Add it to your profile first, then ask me again."
            )
        else:
            parts.append(
                f"I can't add {', '.join(unknown)} because they aren't documented in your profile, and I won't add skills you haven't listed. "
                "Add them to your profile first, then ask me again."
            )
    return " ".join(parts), proposals, "add_skill"


# ---------------------------------------------------------------------------
# Adding bullets grounded in profile facts
# ---------------------------------------------------------------------------


def _profile_bullet_facts(p: dict) -> list[dict]:
    facts: list[dict] = []
    for e in p.get("experience") or []:
        if not isinstance(e, dict):
            continue
        eid = e.get("id") or ""
        label = norm_ws(" ".join(x for x in [e.get("title"), e.get("company")] if x)) or "Experience"
        for field in ("responsibilities", "contributions", "achievements", "business_impact"):
            for i, t in enumerate(e.get(field) or []):
                txt = norm_ws(str(t or ""))
                if txt:
                    facts.append({
                        "text": txt, "ref": f"experience:{eid}:{field}:{i}", "section_id": "sec_experience",
                        "entry_id": eid, "label": label,
                    })
    for pr in p.get("projects") or []:
        if not isinstance(pr, dict):
            continue
        pid = pr.get("id") or ""
        label = norm_ws(pr.get("name") or "") or "Projects"
        for field in ("description", "problem", "contribution", "challenges", "solution", "results"):
            val = pr.get(field)
            if isinstance(val, str) and norm_ws(val):
                facts.append({
                    "text": norm_ws(val), "ref": f"project:{pid}:{field}", "section_id": "sec_projects",
                    "entry_id": pid, "label": label,
                })
    return facts


def _draft_entry(content: dict, section_id: str, entry_id: str) -> dict | None:
    sec = get_section(content, section_id) or {}
    for e in sec.get("entries") or []:
        if isinstance(e, dict) and not e.get("hidden") and (e.get("profile_id") == entry_id or e.get("id") == entry_id):
            return e
    return None


_BULLET_RE = re.compile(
    r"^(?:add|include|write|insert)\s+(?:a\s+|another\s+|one\s+|new\s+)?(?:bullet|point|line)\s+"
    r"(?:about|on|for|showing|highlighting|that\s+shows?|covering)\s+(.+?)(?:\s+(?:to|in|under|for)\s+(?:the\s+|my\s+)?(.+))?$"
)


def handle_add_bullet(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    m = _BULLET_RE.match(text)
    if not m:
        return "Sure — what should the bullet be about? For example, \"add a bullet about mentoring\" and I'll look for matching details already in your profile.", [], "add_bullet"
    topic = norm_ws(m.group(1))
    target_phrase = norm_ws(m.group(2) or "")
    tw = [w for w in content_words(topic) if len(w) >= 2]
    if not tw:
        return "Tell me the topic for the bullet — for example, \"add a bullet about mentoring\".", [], "add_bullet"
    allowed_entry = None
    if target_phrase:
        found, matches = _match_entries(content, target_phrase)
        if found is None:
            if matches:
                return f"There's more than one entry that could match \"{target_phrase}\" — use the full name, or tell me the exact title.", [], "add_bullet"
            return f"I couldn't find an entry matching \"{target_phrase}\" in this resume.", [], "add_bullet"
        sid_a, ent_a, _lbl_a = found
        allowed_entry = (sid_a, ent_a)
    facts = _profile_bullet_facts(p)
    draft_bullets = [norm_ws(b.get("text", "")) for b in iter_bullets(content) if b.get("text")]
    scored: list[tuple[int, int, dict, dict | None]] = []
    already_present: list[dict] = []
    for f in facts:
        if allowed_entry is not None:
            sid_a, ent_a = allowed_entry
            if f["section_id"] != sid_a or f["entry_id"] not in (ent_a.get("id"), ent_a.get("profile_id")):
                continue
        score = 0
        for w in tw:
            if _word_hit(f["text"], w):
                score += 2
            elif _word_hit(f["label"], w):
                score += 1
        if score <= 0:
            continue
        draft_entry = _draft_entry(content, str(f["section_id"]), str(f["entry_id"]))
        if any(is_duplicate_text(f["text"], db, threshold=0.8) or norm(f["text"]) == norm(db) for db in draft_bullets):
            already_present.append(f)
            continue
        scored.append((score, -len(tokens(f["text"])), f, draft_entry))
    if not scored:
        if already_present:
            first = already_present[0]
            same_entry = next((e for e in [first] if _draft_entry(content, str(e["section_id"]), str(e["entry_id"])) is not None), None)
            if same_entry is None:
                return (
                    f"I found a matching detail in your profile ({first['label']}), but that entry isn't in this resume yet. "
                    f"Add the \"{first['label']}\" entry first, then ask me again."
                ), [], "add_bullet"
            return (
                f"That detail is already on this resume as a bullet: \"{_snip(first['text'], 140)}\". "
                "If you want a different angle, add the new detail to your Profile tab first."
            ), [], "add_bullet"
        return (
            f"I couldn't find anything about \"{topic}\" in your profile, and I won't invent details. "
            "Add the real detail to your Profile tab first, then ask me again."
        ), [], "add_bullet"
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    _score, _neg, fact, draft_entry = scored[0]
    if draft_entry is None:
        return (
            f"I found a matching detail in your profile ({fact['label']}), but that entry isn't in this resume yet. "
            f"Add the \"{fact['label']}\" entry first, then ask me again."
        ), [], "add_bullet"
    text_out = clean_bullet(fact["text"])
    op = {
        "op": "add_bullet", "section_id": fact["section_id"], "entry_id": draft_entry.get("id"),
        "text": text_out, "evidence": [fact["ref"]],
    }
    try:
        new_content, _ = apply_ops(content, [op], p, resume)
    except ResumeError as exc:
        return f"I couldn't add that bullet: {exc.message}", [], "add_bullet"
    prop = _ops_proposal(f"Add a bullet from your profile: \"{_snip(text_out, 60)}\"", [op], effect=_words_effect(content, new_content))
    reply = (
        f"I found this in your profile ({fact['label']}): \"{_snip(fact['text'], 180)}\". "
        "Accept the suggestion below to add it as a bullet — it uses the wording already in your profile."
    )
    return reply, [prop], "add_bullet"


# ---------------------------------------------------------------------------
# Generic "add ..." dispatcher
# ---------------------------------------------------------------------------


def _add_hint(p: dict, content: dict) -> str:
    draft_set = _draft_skill_set(content)
    missing_projects = [
        pr for pr in (p.get("projects") or [])
        if isinstance(pr, dict) and pr.get("name") and not any(
            (e.get("profile_id") == pr.get("id") or e.get("id") == pr.get("id")) and not e.get("hidden")
            for e in ((get_section(content, "sec_projects") or {}).get("entries") or []) if isinstance(e, dict)
        )
    ]
    skills_avail = [
        norm_ws(s.get("name")) for s in (p.get("skills") or [])
        if isinstance(s, dict) and s.get("name") and (canonical_skill(s.get("name")) or norm(s.get("name"))) not in draft_set
    ]
    parts = ["I can only add projects, skills or bullet details that are already in your profile."]
    if missing_projects:
        parts.append("Projects not shown yet: " + ", ".join(norm_ws(x.get("name") or "Untitled") for x in missing_projects[:6]) + ".")
    if skills_avail:
        parts.append("Skills in your profile not listed yet: " + ", ".join(skills_avail[:10]) + ".")
    if not missing_projects and not skills_avail:
        parts.append("Everything addable from your profile is already on this resume.")
    return " ".join(parts)


def handle_add(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    if re.match(r"^(?:add|include|write|insert)\s+(?:a\s+|another\s+|one\s+|new\s+)?(?:bullet|point|line)\b", text):
        return handle_add_bullet(resume, p, content, text)
    if re.search(r"\bskills?\b", text):
        return handle_add_skill(resume, p, content, text)
    if re.search(r"\bprojects?\b", text):
        out = handle_add_project_safe(resume, p, content, text)
        if out is not None:
            return out
    m = re.match(
        r"^(?:add|include|put|show|insert|append|bring|display)\s+(?:my\s+|the\s+|a\s+|an\s+)?(.+?)"
        r"(?:\s+(?:to|in|on|into)\s+(?:my\s+|the\s+)?(?:resume|draft|cv))?$",
        text,
    )
    phrase = _clean_phrase(m.group(1)) if m else None
    if not phrase:
        if m:
            return _add_hint(p, content), [], "add"
        return "Tell me what to add — for example, \"Add my Kafka project\", \"Add Kafka to my skills\" or \"Add a bullet about mentoring\". I only use facts already in your profile.", [], "add"
    projects = [x for x in (p.get("projects") or []) if isinstance(x, dict) and x.get("id")]
    pr = _match_project(phrase, projects)
    if pr is not None:
        return project_add_plan(resume, p, content, pr)
    ps = _find_profile_skill(p, phrase)
    if ps is not None:
        name = norm_ws(ps.get("name") or phrase)
        return handle_add_skill(resume, p, content, f"add {name} to my skills")
    skill = _draft_skill_match(content, phrase)
    if skill is not None:
        return f"\"{skill}\" is already listed in the Skills section.", [], "add"
    found, _matches = _match_entries(content, phrase)
    if found is not None:
        _sid, _ent, label = found
        return f"\"{label}\" is already in this resume. You can move or edit it in the editor.", [], "add"
    return f"I couldn't match \"{phrase}\" to anything in your profile, and I won't add content that isn't there. " + _add_hint(p, content), [], "add"


def handle_add_project_safe(resume: GeneratedResume, p: dict, content: dict, text: str):
    from .chat_intents import handle_add_project

    return handle_add_project(resume, p, content, text)


# ---------------------------------------------------------------------------
# Regenerate / rewrite a section from profile facts
# ---------------------------------------------------------------------------


def handle_regenerate(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    mentioned = _mentioned_sections(text)
    explicit = bool(mentioned)
    if not mentioned:
        mentioned = ["sec_summary"]
    mentioned = [sid for sid in mentioned if get_section(content, sid)][:2]
    if not mentioned:
        return "Which section should I rewrite? You can say \"rewrite my summary\", \"rewrite the experience section\" or \"rebuild the skills section\".", [], "regenerate_section"
    snap = resume.job_snapshot or None
    reqs = _job_reqs(resume)
    evaluation = _evaluation(resume, p)
    kind = "tailored" if snap else "general"
    proposals: list[dict] = []
    notes: list[str] = []
    for sid in mentioned:
        label = SECTION_LABELS.get(sid, sid)
        try:
            new_content = regenerate_section_in_content(
                content, sid, p, kind=kind, requirements=reqs, evaluation=evaluation,
                selection=resume.selection, has_job=bool(snap),
            )
        except Exception as exc:
            notes.append(f"I couldn't rebuild the {label} section ({exc}).")
            continue
        before_sec = get_section(content, sid) or {}
        after_sec = get_section(new_content, sid) or {}
        if before_sec == after_sec:
            notes.append(f"The {label} section already matches your profile — nothing to change.")
            continue
        proposals.append(_regen_proposal(f"Rebuild the {label} section from your profile", sid, effect=_words_effect(content, new_content)))
    if not proposals:
        return " ".join(notes) or "Nothing to rebuild.", [], "regenerate_section"
    names = ", ".join(SECTION_LABELS.get(str(prop.get("section_id") or ""), "") for prop in proposals)
    if explicit:
        reply = (
            f"I can rebuild the {names} section from the facts in your profile — no new information is added. "
            "Accept the suggestion below to apply it."
        )
    else:
        reply = (
            f"I assumed you meant the summary. I can rebuild the {names} section from the facts in your profile — no new information is added. "
            "Accept the suggestion below to apply it, or name another section (for example, \"rewrite the experience section\")."
        )
    if notes:
        reply += " " + " ".join(notes)
    return reply, proposals, "regenerate_section"
