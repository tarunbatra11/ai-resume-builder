from __future__ import annotations

import copy
import re

from ..models import GeneratedResume, utcnow
from .chat_common import (
    GENERIC_ENTRY_WORDS,
    ORDINALS,
    SECTION_KEYWORDS,
    SECTION_LABELS,
    _draft_skill_match,
    _draft_skill_set,
    _draft_skills,
    _entry_label_for,
    _evaluation,
    _find_profile_skill,
    _has_digit,
    _job_reqs,
    _layout_pages,
    _match_entries,
    _match_project,
    _ops_proposal,
    _project_visible,
    _regen_proposal,
    _section_from_phrase,
    _snip,
    _template_proposal,
    _word_hit,
    _words_effect,
)
from .content import TEMPLATES, TEMPLATE_ORDER, get_section, iter_bullets, template_info
from .export import analyze_layout
from .generator import SECTION_IDS, content_word_count, regenerate_section_in_content
from .resume_service import ResumeError, apply_ops
from .textutil import canonical_skill, clean_bullet, content_words, is_duplicate_text, iso, norm, norm_ws, tokens, word_in

TEMPLATE_ALIASES: list[tuple[str, list[str]]] = [
    ("ats_simple", [r"\bats[\s\-_]*simple\b", r"\bats[\s\-_]*friendly\b", r"\bats[\s\-_]*ready\b", r"\bats[\s\-_]*proof\b", r"\bats[\s\-_]*format\b", r"\bats\b", r"\bplain\s+(?:template|format|layout|design)\b"]),
    ("classic", [r"\bclassic\b"]),
    ("modern", [r"\bmodern\b"]),
    ("professional", [r"\bprofessional\b"]),
    ("minimal", [r"\bminimal(?:ist)?\b", r"\bsimple\s+(?:template|layout|design)\b"]),
    ("creative", [r"\bcreative\b"]),
    ("executive", [r"\bexecutive\b"]),
]
TEMPLATE_CUES = [
    r"\btemplate\b", r"\btheme\b", r"\blayout\b", r"\bdesign\b", r"\bstyle\b", r"\bformat\b", r"\bats\b",
    r"^make\s+it\b", r"^make\s+(?:my|the)\s+resume\b", r"\blook\b", r"\bswitch\b", r"\bchange\b", r"^use\b",
    r"^apply\b", r"^try\b", r"\bchoose\b", r"\bset\s+(?:the\s+|my\s+)?template\b",
]
TEMPLATE_TOPIC_RE = re.compile(r"\b(template|theme|layout|design|style|format|ats)\b")

_SHORTEN_RE = re.compile(
    r"\b(shorten|condense|trim|cut\s+down|reduce|one[\s\-]?page|1[\s\-]?page|two[\s\-]?page|too\s+long|shorter|more\s+concise|concise|compact|"
    r"fit\s+(?:it\s+)?(?:on|onto|to|into|in)\s+(?:one|1|two|2|a)\s+pages?|single[\s\-]page)\b"
)
_QUANTIFY_RE = re.compile(r"\b(quantif\w*|metrics?|measurable|numerical|numbers?|percentages?|figures)\b")
_QUANTIFY_CUE_RE = re.compile(r"\b(add|more|make|include|show|put|need|want|with|lack|lacks|lacking|missing|no|some|bring)\b")
_REMOVE_START_RE = re.compile(r"^(?:remove|delete|drop|hide|cut|exclude|omit|take(?:\s+out)?|leave\s+out)\b")
_ADD_START_RE = re.compile(r"^(?:add|include|put|show|insert|append|bring|display|write)\b")
_REGEN_RE = re.compile(r"\b(rewrite|regenerate|rebuild|refresh|improve|polish|tighten|reword|rephrase|revamp|rework|crisper|stronger|punchier)\b")
_MAKE_BETTER_RE = re.compile(r"\b(make|turn)\b.*\b(better|clearer|stronger|sharper)\b")
_HELP_RE = re.compile(r"^(help|what can you do|what do you do|how does this work|how do i use this|commands|options|what are my options|\?)$")
_GREETING_RE = re.compile(r"^(hi|hello|hey|yo|good (?:morning|afternoon|evening)|thanks|thank you|thx)\b")
_CONFIRM_RE = re.compile(
    r"^(?:yes|y|yeah|yep|yup|sure|ok|okay|accept|approve|apply|confirm|do it|go ahead|sounds good|looks good|please do)"
    r"(?:[\s,]+(?:please|them|all|it|those|that|the changes|the suggestions|now))*$"
)
_CANCEL_RE = re.compile(
    r"^(?:no|n|nope|nah|reject|cancel|discard|decline|skip|later|not now|don'?t|dont|never\s*mind)"
    r"(?:[\s,]+(?:please|them|all|it|those|that|the changes|the suggestions|now))*$"
)
_CANCEL_TARGET_RE = re.compile(r"\b(cancel|never\s*mind|nevermind|forget\s+it|none|nope|no|don'?t|dont|not\s+now|skip|stop)\b")
_TEMPLATE_START_RE = re.compile(r"^(?:add|include|remove|delete|hide|move|put|rewrite|shorten)\b")


# ---------------------------------------------------------------------------
# Intent predicates
# ---------------------------------------------------------------------------


def is_confirm(text: str) -> bool:
    return bool(_CONFIRM_RE.match(text))


def is_cancel(text: str) -> bool:
    return bool(_CANCEL_RE.match(text))


def is_help_or_greeting(text: str) -> bool:
    return bool(_HELP_RE.match(text) or _GREETING_RE.match(text))


def is_shorten(text: str) -> bool:
    return bool(_SHORTEN_RE.search(text))


def is_quantify(text: str) -> bool:
    if not _QUANTIFY_RE.search(text):
        return False
    if re.search(r"quantif", text):
        return True
    return bool(_QUANTIFY_CUE_RE.search(text))


def _template_from_text(text: str) -> str | None:
    for tpl, patterns in TEMPLATE_ALIASES:
        for pat in patterns:
            if re.search(pat, text):
                return tpl
    return None


def is_template_intent(text: str) -> bool:
    tpl = _template_from_text(text)
    topic = bool(TEMPLATE_TOPIC_RE.search(text))
    if tpl is not None:
        if _TEMPLATE_START_RE.match(text) and not topic and tpl != "ats_simple":
            return False
        return bool(topic or any(re.search(c, text) for c in TEMPLATE_CUES))
    return topic


def is_move(text: str) -> bool:
    if re.match(r"^(?:move|shift)\b", text):
        return True
    if re.match(r"^(?:put|place)\b", text) and re.search(r"\b(section|top|bottom|beginn?ing|end|first|last|before|after|up|down)\b", text):
        return True
    if re.match(r"^make\b", text) and re.search(r"\b(first|last|top|bottom)\b", text) and _parse_move(text) is not None:
        return True
    return False


def is_remove(text: str) -> bool:
    return bool(_REMOVE_START_RE.match(text))


def is_add(text: str) -> bool:
    return bool(_ADD_START_RE.match(text))


_OUT_OF_SCOPE_RE = re.compile(
    r"\b(?:cover\s+letter|coverletter|motivation\s+letter|resignation|recommendation\s+letter|"
    r"linkedin\s+(?:post|profile|summary|message)|salary|negotiat\w*|"
    r"interview\s+(?:prep\w*|questions?|answers?|coaching)|job\s+offer|visa|"
    r"blog\s+post|tweet|instagram|facebook|whatsapp|essay|personal\s+statement|"
    r"email\s+to\s+(?:a\s+|the\s+)?(?:recruiter|hiring|employer)|reach\s+out\s+to\s+(?:a\s+|the\s+)?recruiter)\b"
)


def is_out_of_scope(text: str) -> bool:
    return bool(_OUT_OF_SCOPE_RE.search(norm(text)))


def _mentioned_sections(text: str) -> list[str]:
    t = norm(text)
    found: list[tuple[int, str]] = []
    for sid, kws in SECTION_KEYWORDS:
        best = None
        for kw in kws:
            pat = r"(?<![a-z0-9])" + re.escape(kw).replace(r"\ ", r"[\s\-]+") + r"(?![a-z0-9])"
            m = re.search(pat, t)
            if m and (best is None or m.start() < best):
                best = m.start()
        if best is not None:
            found.append((best, sid))
    found.sort()
    return [sid for _, sid in found]


def is_regen(text: str) -> bool:
    if _REGEN_RE.search(text):
        return True
    if _MAKE_BETTER_RE.search(text) and _mentioned_sections(text):
        return True
    return False


def looks_like_other_intent(text: str) -> bool:
    if is_help_or_greeting(text) or is_shorten(text) or is_quantify(text) or is_template_intent(text):
        return True
    if is_move(text) or is_remove(text) or is_add(text) or is_regen(text):
        return True
    if is_confirm(text) or is_cancel(text):
        return True
    return False


# ---------------------------------------------------------------------------
# Shorten / one page
# ---------------------------------------------------------------------------


def _shorten_summary_text(text: str, max_words: int) -> str | None:
    t = norm_ws(text)
    if not t:
        return None
    if len(tokens(t)) <= max_words:
        return None
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", t) if s.strip()]
    if not sentences:
        return None
    kept: list[str] = []
    count = 0
    for s in sentences:
        w = len(tokens(s))
        if kept and count + w > max_words:
            break
        kept.append(s)
        count += w
        if count >= max_words:
            break
    out = " ".join(kept).strip()
    first = sentences[0]
    if len(tokens(out)) > max_words and re.search(r"[,;]", first):
        parts = re.split(r"(?<=[,;])\s+", first)
        acc: list[str] = []
        for part in parts:
            if acc and len(tokens(" ".join(acc + [part]))) > max_words:
                break
            acc.append(part)
        cand = " ".join(acc).strip().rstrip(",;")
        if cand:
            if not cand.endswith((".", "!", "?")):
                cand += "."
            if len(tokens(cand)) < len(tokens(out)):
                out = cand
    if not out:
        return None
    if not out.endswith((".", "!", "?")):
        out += "."
    if norm(out) == norm(t):
        return None
    return out[:900]


def _shorten_candidates(content: dict) -> list[dict]:
    cands: list[dict] = []
    for sec_id in ("sec_projects", "sec_experience"):
        sec = get_section(content, sec_id)
        if not sec or sec.get("hidden"):
            continue
        entries = [e for e in (sec.get("entries") or []) if isinstance(e, dict) and not e.get("hidden")]
        with_b: list[tuple[dict, list[dict]]] = []
        for e in entries:
            bl = [b for b in (e.get("bullets") or []) if isinstance(b, dict) and norm_ws(b.get("text", "")) and b.get("id")]
            if bl:
                with_b.append((e, bl))
        for e, bl in reversed(with_b):
            if len(bl) > 1:
                for i in sorted(range(1, len(bl)), key=lambda i: (1 if _has_digit(bl[i].get("text", "")) else 0, -i)):
                    text = bl[i].get("text", "")
                    cands.append({
                        "section_id": sec_id, "entry_id": e.get("id"), "bullet_id": bl[i].get("id"),
                        "text": text, "words": max(1, len(tokens(text))), "label": _entry_label_for(sec_id, e),
                    })
        for e, bl in reversed(with_b):
            if sec_id == "sec_experience" and with_b and e is with_b[0][0]:
                continue
            text = bl[0].get("text", "")
            cands.append({
                "section_id": sec_id, "entry_id": e.get("id"), "bullet_id": bl[0].get("id"),
                "text": text, "words": max(1, len(tokens(text))), "label": _entry_label_for(sec_id, e),
            })
    return cands


def handle_shorten(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    words = content_word_count(content)
    pages, _layout = _layout_pages(resume, content)
    one_page = bool(re.search(r"\b(one|1)[\s\-]?page\b|\b(?:on|onto|to|into|in)\s+(?:a\s+|one\s+|1\s+)?page\b|\bsingle[\s\-]page\b", text))
    if one_page:
        budget = max(80, words - 420) if pages >= 2 else (60 if words > 320 else 0)
    elif pages >= 3:
        budget = (pages - 2) * 420 + 120
    elif pages == 2:
        budget = 110
    else:
        budget = 60 if words > 300 else 0

    proposals: list[dict] = []
    removed_words = 0

    summary_sec = get_section(content, "sec_summary")
    summary_text = norm_ws(summary_sec.get("text", "")) if summary_sec else ""
    summary_tokens = len(tokens(summary_text)) if summary_text else 0
    limit = 35 if pages >= 2 else 30
    if summary_text and (pages >= 2 or summary_tokens > 70 or (words > 300 and summary_tokens > 55)):
        short = _shorten_summary_text(summary_text, limit)
        if short:
            op = {"op": "set_summary", "text": short}
            try:
                after, _ = apply_ops(content, [op], p, resume)
            except Exception:
                after = None
            if after is not None and norm_ws((get_section(after, "sec_summary") or {}).get("text")) == norm_ws(short):
                saved = max(0, summary_tokens - len(tokens(short)))
                removed_words += saved
                proposals.append(_ops_proposal(
                    f"Shorten the summary ({summary_tokens} → {len(tokens(short))} words)", [op], effect=_words_effect(content, after),
                ))

    selected: list[dict] = []
    if budget > 0:
        for c in _shorten_candidates(content):
            if len(selected) >= 8:
                break
            if removed_words >= budget and selected:
                break
            selected.append(c)
            removed_words += c["words"]

    for c in selected:
        op = {"op": "delete_bullet", "section_id": c["section_id"], "entry_id": c["entry_id"], "bullet_id": c["bullet_id"]}
        desc = f"Remove a bullet from {c['label'] or SECTION_LABELS.get(c['section_id'], 'Experience')}: \"{_snip(c['text'], 60)}\""
        proposals.append(_ops_proposal(desc, [op], effect={"word_delta": -c["words"], "words_removed": c["words"]}))

    prefix = ""
    if pages >= 3:
        prefix = f"This resume estimates at {pages} pages (the usual limit is 2). "
        if selected and removed_words > 0:
            projected = max(1, (words - removed_words + 429) // 430)
            if projected < pages:
                prefix += f"Trimming should bring it down to about {min(projected, 2)} pages. "
    elif pages == 2:
        prefix = "This resume is about 2 pages long. "

    if not proposals:
        if pages == 1 and budget <= 0:
            return "It already looks concise — about one page and no safe trims left. If something isn't relevant to this role, hide a section or delete a bullet in the editor.", [], "shorten"
        return (
            f"{prefix}I couldn't find bullets that can be removed safely without dropping useful facts. "
            "You can hide a section or delete a bullet directly in the editor if something isn't relevant to this role."
        ).strip(), [], "shorten"
    reply = (
        f"{prefix}I prepared {len(proposals)} suggestion(s) that cut roughly {removed_words} words without adding anything new. "
        "Review them below and accept the ones you want — nothing changes until you accept (and you can undo after)."
    )
    return reply.strip(), proposals, "shorten"


# ---------------------------------------------------------------------------
# Quantify refusal
# ---------------------------------------------------------------------------


def handle_quantify(resume: GeneratedResume, content: dict) -> tuple[str, list[dict], str]:
    unquantified = []
    for b in iter_bullets(content):
        t = norm_ws(b.get("text", ""))
        if t and not _has_digit(t):
            unquantified.append(t)
    lines = "\n".join(f"• {_snip(t, 130)}" for t in unquantified[:3])
    if lines:
        reply = (
            "I can't add numbers or metrics that aren't in your experience — inventing metrics would misrepresent you. "
            "These bullets don't show a measurable result yet:\n" + lines +
            "\nAdd the real figures in the editor, or record the measured outcome in your profile and ask me to rewrite the section."
        )
    else:
        reply = (
            "I can't invent numbers or metrics — every metric has to come from your real experience. "
            "If you have measured results that aren't on the resume yet, add them to your profile and ask me to rewrite or add a bullet."
        )
    return reply, [], "quantify"


# ---------------------------------------------------------------------------
# Template switching
# ---------------------------------------------------------------------------


def handle_template(resume: GeneratedResume, content: dict, text: str) -> tuple[str, list[dict], str] | None:
    tpl = _template_from_text(text)
    explicit_topic = bool(TEMPLATE_TOPIC_RE.search(text))
    cued = any(re.search(cue, text) for cue in TEMPLATE_CUES)
    if tpl is None and not explicit_topic:
        return None
    if tpl is None:
        reply = (
            f"Available templates: {', '.join(template_info(t)['name'] for t in TEMPLATE_ORDER)}. "
            "ATS Simple is the safest for applicant tracking systems; Creative is not ATS-friendly. "
            "Which one would you like? For example: \"Use the Modern template\"."
        )
        return reply, [], "template_list"
    if _TEMPLATE_START_RE.match(text) and not explicit_topic and tpl != "ats_simple":
        return None
    name = template_info(tpl)["name"]
    if tpl == resume.template:
        return f"You're already using the {name} template. Nothing to change — tell me if you'd like to try a different one.", [], "template"
    new_content = copy.deepcopy(content)
    new_content["template"] = tpl
    try:
        layout = analyze_layout(new_content, tpl, resume.format_options)
        pages = layout.get("pages")
        overflow = bool(layout.get("overflow"))
        warning = layout.get("warning")
    except Exception:
        pages, overflow, warning = None, False, None
    effect = {"words_before": content_word_count(content), "words_after": content_word_count(content), "word_delta": 0, "pages": pages, "overflow": overflow}
    prop = _template_proposal(f"Switch template to {name}", tpl, effect=effect)
    reply = f"Switching to {name} only changes styling — your text stays exactly the same. "
    if overflow:
        reply += (warning or f"{name} makes this resume {pages} pages long.") + " You can still apply it, compact it, or switch back."
    else:
        reply += "Accept the suggestion below to apply it."
    return reply, [prop], "template"


# ---------------------------------------------------------------------------
# Moving sections
# ---------------------------------------------------------------------------


def _parse_move(text: str):
    patterns = [
        ("rel", r"^(?:move|put|place|shift)\s+(?:the\s+)?(.+?)\s+(?:section\s+)?(before|after)\s+(?:the\s+)?(.+?)(?:\s+section)?$"),
        ("simple", r"^(?:move|put|place|shift)\s+(?:the\s+)?(.+?)\s+(?:section\s+)?(?:to\s+)?(?:the\s+)?(top|bottom|end|beginning|first|last)\b.*$"),
        ("updown", r"^(?:move|put|shift)\s+(?:the\s+)?(.+?)\s+(?:section\s+)?(up|down)\b.*$"),
        ("simple", r"^(?:put|place)\s+(?:the\s+)?(.+?)\s+section\s+(?:at\s+)?(?:the\s+)?(top|bottom|end|beginning|first|last)\b.*$"),
        ("simple", r"^make\s+(?:the\s+)?(.+?)\s+(?:section\s+)?(first|last)\b.*$"),
    ]
    for kind, pat in patterns:
        m = re.match(pat, text)
        if m:
            return kind, m
    return None


def handle_move(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    parsed = _parse_move(text)
    if parsed is None:
        return "Tell me which section to move and where — for example, \"Move Education to the top\" or \"Put Skills after Experience\".", [], "move"
    kind, m = parsed
    sections = content.get("sections") or []
    ids = [s.get("id") for s in sections if isinstance(s, dict)]
    sid = _section_from_phrase(m.group(1))
    if not sid or sid not in ids:
        present = ", ".join(
            SECTION_LABELS.get(str(i), str(i)) for i in ids if (get_section(content, str(i)) or {}).get("hidden") is not True
        )
        return f"I couldn't find that section in this resume. Sections you can move: {present}.", [], "move"
    idx = ids.index(sid)
    label = SECTION_LABELS.get(sid, sid)
    n = len(ids)
    where = ""
    if kind == "rel":
        direction = m.group(2)
        ref_sid = _section_from_phrase(m.group(3))
        if not ref_sid or ref_sid not in ids:
            return "I couldn't find the reference section. Try naming a section that exists, like \"before Experience\".", [], "move"
        if ref_sid == sid:
            return f"The {label} section is already right there — nothing to move.", [], "move"
        ridx = ids.index(ref_sid)
        if direction == "before":
            target = ridx - 1 if ridx > idx else ridx
        else:
            target = ridx if ridx > idx else ridx + 1
        where = f"{direction} {SECTION_LABELS.get(ref_sid, ref_sid)}"
    elif kind == "updown":
        direction = m.group(2)
        target = idx - 1 if direction == "up" else idx + 1
        target = max(0, min(n - 1, target))
        where = "up one position" if direction == "up" else "down one position"
    else:
        w = m.group(2)
        if w in ("top", "beginning", "first"):
            target = 0
            where = "to the top"
        else:
            target = n - 1
            where = "to the bottom"
    if target == idx:
        return f"The {label} section is already in that position.", [], "move"
    op = {"op": "move_section", "section_id": sid, "position": target}
    try:
        apply_ops(content, [op], p, resume)
    except ResumeError as exc:
        return f"I couldn't move the {label} section: {exc.message}", [], "move"
    prop = _ops_proposal(f"Move the {label} section {where}", [op])
    reply = f"I can move the {label} section {where}. Accept the suggestion below to reorder the sections — the text stays the same."
    return reply, [prop], "move"


# ---------------------------------------------------------------------------
# Removing / hiding things
# ---------------------------------------------------------------------------


def _section_hide_plan(resume: GeneratedResume, p: dict, content: dict, sid: str) -> tuple[str, list[dict], str]:
    sec = get_section(content, sid)
    label = SECTION_LABELS.get(sid, sid)
    if not sec:
        return f"This resume doesn't have a {label} section.", [], "remove"
    if sec.get("hidden"):
        return f"The {label} section is already hidden.", [], "remove"
    op = {"op": "set_section_hidden", "section_id": sid, "hidden": True}
    try:
        apply_ops(content, [op], p, resume)
    except ResumeError as exc:
        return f"I couldn't hide the {label} section: {exc.message}", [], "remove"
    prop = _ops_proposal(f"Hide the {label} section", [op])
    return (
        f"I can hide the {label} section on this resume — your profile keeps the information and you can unhide it any time. "
        "Accept the suggestion below to apply it."
    ), [prop], "remove"


def _skill_remove_plan(resume: GeneratedResume, p: dict, content: dict, phrase: str) -> tuple[str, list[dict], str]:
    match = _draft_skill_match(content, phrase)
    if match is None:
        if _find_profile_skill(p, phrase) is not None:
            return f"\"{norm_ws(phrase)}\" isn't listed in this resume's Skills section, so there's nothing to remove.", [], "remove"
        return f"I couldn't find the skill \"{norm_ws(phrase)}\" in this resume.", [], "remove"
    op = {"op": "remove_skill", "skill": match}
    try:
        apply_ops(content, [op], p, resume)
    except ResumeError as exc:
        return f"I couldn't remove {match}: {exc.message}", [], "remove"
    prop = _ops_proposal(f"Remove skill: {match}", [op])
    return f"I can remove {match} from the Skills section. Accept the suggestion below to apply it (it only changes this resume, not your profile).", [prop], "remove"


def _entry_remove_plan(resume: GeneratedResume, p: dict, content: dict, sid: str, entry: dict, label: str) -> tuple[str, list[dict], str]:
    op = {"op": "delete_entry", "section_id": sid, "entry_id": entry.get("id")}
    try:
        apply_ops(content, [op], p, resume)
    except ResumeError as exc:
        return f"I couldn't remove that entry: {exc.message}", [], "remove"
    prop = _ops_proposal(f"Remove {label} from {SECTION_LABELS.get(sid, sid)}", [op])
    return f"I can remove \"{label}\" from this resume. Accept the suggestion below to apply it — you can undo afterwards if you change your mind.", [prop], "remove"


_REMOVE_VERBS = r"(?:remove|delete|drop|hide|cut|exclude|omit|take(?:\s+out)?|leave\s+out)"


def handle_remove(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str]:
    m = re.match(r"^" + _REMOVE_VERBS + r"\s+(?:the\s+)?(.+?)\s+section(?:\s+(?:from|off|out\s+of)\s+.*)?$", text)
    if m:
        sid = _section_from_phrase(m.group(1))
        if sid:
            return _section_hide_plan(resume, p, content, sid)
    m = re.match(r"^" + _REMOVE_VERBS + r"\s+(?:the\s+)?(?:skill\s+)?(.+?)\s+(?:from|off|out\s+of)\s+(?:my\s+|the\s+)?skills?(?:\s+section)?(?:\s+(?:on|in)\s+.*)?$", text)
    if m:
        return _skill_remove_plan(resume, p, content, m.group(1))
    m = re.match(r"^" + _REMOVE_VERBS + r"\s+(?:the\s+)?skill\s+(.+?)(?:\s+(?:from|off|out\s+of)\s+.*)?$", text)
    if m:
        return _skill_remove_plan(resume, p, content, m.group(1))
    m = re.match(r"^" + _REMOVE_VERBS + r"\s+(?:the\s+|my\s+)?(.+?)(?:\s+(?:from|off|out\s+of)\s+(?:my\s+|the\s+)?(?:resume|draft|cv))?$", text)
    if not m:
        return "Tell me what to remove — for example, \"Remove the Certifications section\" or \"Hide the Creative Writing project\".", [], "remove"
    phrase = norm_ws(m.group(1))
    if not phrase:
        return "Tell me what to remove — for example, \"Remove the Certifications section\".", [], "remove"
    if re.search(r"\bsection\b", phrase):
        sid = _section_from_phrase(re.sub(r"\bsection\b", "", phrase))
        if sid:
            return _section_hide_plan(resume, p, content, sid)
    skill = _draft_skill_match(content, phrase)
    if skill is not None:
        return _skill_remove_plan(resume, p, content, phrase)
    found, matches = _match_entries(content, phrase)
    if found is not None:
        sid, entry, label = found
        return _entry_remove_plan(resume, p, content, sid, entry, label)
    if matches:
        names = "\n".join(f"• {lbl}" for _, _, lbl in matches[:5])
        return f"I found more than one match for \"{phrase}\":\n{names}\nWhich one do you mean? Use its full name, or edit it directly in the editor.", [], "remove"
    sid = _section_from_phrase(phrase)
    if sid and get_section(content, sid):
        return _section_hide_plan(resume, p, content, sid)
    draft_skills = _draft_skills(content)
    hint = ""
    if draft_skills:
        hint = " Skills currently listed: " + ", ".join(draft_skills[:10]) + "."
    return f"I couldn't find \"{phrase}\" in this resume, so I don't want to guess.{hint} Try naming the project, role, section or skill exactly as it appears.", [], "remove"


# ---------------------------------------------------------------------------
# Adding projects
# ---------------------------------------------------------------------------

_PROJECT_PATTERNS = [
    r"^(?:add|include|put|show|insert|bring|display)\s+(?:in\s+)?(?:my\s+|the\s+|a\s+|an\s+|another\s+|other\s+|new\s+|this\s+|that\s+)?(.+?)\s+projects?(?:\s+(?:to|in|on|into)\s+(?:my\s+|the\s+)?(?:resume|draft|cv))?$",
    r"^(?:add|include|put|show|insert|bring|display)\s+(?:in\s+)?(?:the\s+|a\s+|an\s+|my\s+)?projects?\s*[:\-]?\s+(.+?)(?:\s+(?:to|in|on|into)\s+(?:my\s+|the\s+)?(?:resume|draft|cv))?$",
    r"^(?:add|include|put|show|insert|bring|display)\s+(?:in\s+)?(?:my\s+|the\s+|a\s+|an\s+|another\s+|other\s+|new\s+|this\s+|that\s+)?projects?(?:\s+(?:to|in|on|into)\s+(?:my\s+|the\s+)?(?:resume|draft|cv))?$",
]
_PHRASE_QUALIFIERS = {"a", "an", "the", "another", "other", "my", "me", "new", "this", "that", "one", "more", "old", "first", "second", "something", "it", "anything"}


def _clean_phrase(phrase: str | None) -> str | None:
    p = norm_ws(phrase or "").strip(" :,-")
    prev = None
    while p != prev:
        prev = p
        p = re.sub(r"^(?:me\s+)?(?:the|a|an|my|another|other|new|this|that)\s+", "", p, flags=re.I).strip(" :,-")
    if not p or norm(p) in _PHRASE_QUALIFIERS:
        return None
    return p


def _missing_projects(p: dict, content: dict) -> list[dict]:
    return [
        pr for pr in (p.get("projects") or [])
        if isinstance(pr, dict) and pr.get("id") and not _project_visible(content, pr.get("id"))
    ]


def project_add_plan(resume: GeneratedResume, p: dict, content: dict, project: dict) -> tuple[str, list[dict], str]:
    pid = project.get("id")
    name = norm_ws(project.get("name") or "Untitled project")
    if _project_visible(content, pid):
        return f"\"{name}\" is already included in this resume. You can hide, reorder or edit it in the editor.", [], "add_project"
    op = {"op": "add_project", "project_id": pid}
    try:
        new_content, _ = apply_ops(content, [op], p, resume)
    except ResumeError as exc:
        return f"I couldn't add \"{name}\": {exc.message}", [], "add_project"
    prop = _ops_proposal(f"Add project: {name}", [op], effect=_words_effect(content, new_content))
    reply = f"I can add your project \"{name}\" from your profile. Accept the suggestion below to include it — only details already in your profile are used."
    return reply, [prop], "add_project"


def _ask_which_project(resume: GeneratedResume, missing: list[dict]) -> tuple[str, list[dict], str]:
    cands = missing[:6]
    resume.last_chat_target = {
        "type": "project_choice",
        "candidates": [
            {"index": i + 1, "project_id": pr.get("id"), "name": norm_ws(pr.get("name") or "Untitled project")}
            for i, pr in enumerate(cands)
        ],
        "at": iso(utcnow()),
    }
    lines = "\n".join(f"{i}. {norm_ws(pr.get('name') or 'Untitled project')}" for i, pr in enumerate(cands, 1))
    more = f"\n(+{len(missing) - len(cands)} more in the editor)" if len(missing) > len(cands) else ""
    first_tokens = tokens(cands[0].get("name") or "")
    first_word = first_tokens[0] if first_tokens else "first"
    reply = (
        f"You have {len(missing)} projects that aren't shown in this resume:\n{lines}{more}\n\n"
        f"Which one should I add? Say the name (for example, \"the {first_word} one\") or \"the first one\". Say \"cancel\" to skip."
    )
    return reply, [], "project_choice_question"


def handle_add_project(resume: GeneratedResume, p: dict, content: dict, text: str) -> tuple[str, list[dict], str] | None:
    matched = False
    phrase = None
    for pat in _PROJECT_PATTERNS:
        m = re.match(pat, text)
        if m:
            matched = True
            phrase = _clean_phrase(m.group(1)) if m.groups() else None
            break
    if not matched:
        return None
    projects = [x for x in (p.get("projects") or []) if isinstance(x, dict) and x.get("id")]
    if not projects:
        return "Your profile doesn't list any projects yet, and I only add projects that are already in your profile. Add one in your Profile tab first.", [], "add_project"
    if phrase:
        pr = _match_project(phrase, projects)
        if pr is None:
            names = "; ".join(f"\"{norm_ws(x.get('name') or 'Untitled')}\"" for x in projects[:8])
            return f"I couldn't find a project called \"{phrase}\" in your profile. I only add projects that exist in your profile — your projects are: {names}.", [], "add_project"
        return project_add_plan(resume, p, content, pr)
    missing = _missing_projects(p, content)
    if not missing:
        return "All of your profile projects are already included in this resume. You can add a new project in your Profile tab if you need one.", [], "add_project"
    if len(missing) == 1:
        return project_add_plan(resume, p, content, missing[0])
    return _ask_which_project(resume, missing)


def resolve_project_choice(resume: GeneratedResume, p: dict, content: dict, message: str) -> dict:
    target = resume.last_chat_target if isinstance(resume.last_chat_target, dict) else {}
    cands = [c for c in (target.get("candidates") or []) if isinstance(c, dict)]
    if not cands:
        return {"action": "none", "reply": "", "proposals": []}
    projects = {x.get("id"): x for x in (p.get("projects") or []) if isinstance(x, dict)}
    cand_projects = [projects[c["project_id"]] for c in cands if c.get("project_id") in projects]
    if len(tokens(message)) <= 5 and _CANCEL_TARGET_RE.search(message):
        return {"action": "cancel", "reply": "Okay, I won't add a project. Tell me if there's anything else you'd like to change.", "proposals": []}
    if not cand_projects:
        return {"action": "cancel", "reply": "Those projects are no longer in your profile, so there's nothing to add.", "proposals": []}
    selected: list[dict] = []
    if re.search(r"\b(both|all(?:\s+of\s+them)?|every\s*one|everything|all\s+of\s+those|all\s+of\s+these)\b", message):
        selected = list(cand_projects)
    if not selected:
        match = _match_project(message, cand_projects)
        if match is not None:
            selected = [match]
    if not selected:
        for i in range(1, min(len(cand_projects), 6) + 1):
            for w in ORDINALS[i]:
                if w.isdigit():
                    hit = re.search(r"(?<![a-z0-9])#?" + w + r"(?![a-z0-9])", message)
                else:
                    hit = re.search(r"\b" + re.escape(w) + r"\b", message)
                if hit:
                    selected = [cand_projects[i - 1]]
                    break
            if selected:
                break
    if not selected and re.search(r"\b(last|final)\b", message):
        selected = [cand_projects[-1]]
    if not selected:
        return {
            "action": "unresolved",
            "reply": "I didn't catch which project you meant. Please say its name or number — for example, \"the first one\" — or say \"cancel\".",
            "proposals": [],
        }
    proposals: list[dict] = []
    added: list[str] = []
    notes: list[str] = []
    for pr in selected:
        reply, props, _intent = project_add_plan(resume, p, content, pr)
        if props:
            proposals.extend(props)
            added.append(norm_ws(pr.get("name") or "Untitled project"))
        else:
            notes.append(reply)
    if proposals:
        names = ", ".join(f"\"{n}\"" for n in added)
        reply = f"Got it — I can add {names} from your profile. Accept the suggestion below to include {'them' if len(proposals) > 1 else 'it'}."
        if notes:
            reply += " " + " ".join(notes)
        return {"action": "resolved", "reply": reply, "proposals": proposals}
    return {"action": "resolved", "reply": " ".join(notes) or "Nothing to add.", "proposals": []}
