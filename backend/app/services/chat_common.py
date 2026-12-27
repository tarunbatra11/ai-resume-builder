from __future__ import annotations

import re

from ..models import GeneratedResume, Profile, new_id, utcnow
from .content import content_text, entry_display_line, get_section, template_info
from .export import analyze_layout
from .generator import content_word_count
from .job_analysis import evaluate_requirements
from .profile_store import ensure_profile_shape
from .textutil import canonical_skill, content_words, iso, norm, norm_ws, tokens, word_in

CHAT_HISTORY_LIMIT = 200

SECTION_LABELS = {
    "sec_summary": "Summary",
    "sec_experience": "Experience",
    "sec_projects": "Projects",
    "sec_education": "Education",
    "sec_skills": "Skills",
    "sec_certifications": "Certifications",
    "sec_achievements": "Achievements",
    "sec_additional": "Additional Information",
}

SECTION_KEYWORDS: list[tuple[str, list[str]]] = [
    ("sec_summary", ["professional summary", "summary", "profile", "objective", "about me"]),
    ("sec_experience", ["work experience", "experience", "employment", "work history", "jobs"]),
    ("sec_projects", ["projects", "project"]),
    ("sec_education", ["education", "academics", "academic background"]),
    ("sec_skills", ["technical skills", "skills", "skill", "technologies", "tech stack"]),
    ("sec_certifications", ["certifications", "certification", "certificates", "licenses"]),
    ("sec_achievements", ["achievements", "achievement", "awards", "honors", "accomplishments"]),
    ("sec_additional", ["additional information", "additional", "other information", "languages", "volunteering", "interests"]),
]

GENERIC_ENTRY_WORDS = {
    "project", "projects", "experience", "experiences", "job", "jobs", "role", "roles", "position",
    "work", "resume", "cv", "old", "older", "new", "newer", "current", "recent", "last", "first",
    "previous", "section", "entry", "item", "my", "the",
}

ORDINALS = {
    1: ["first", "1st", "1", "one"],
    2: ["second", "2nd", "2", "two"],
    3: ["third", "3rd", "3", "three"],
    4: ["fourth", "4th", "4", "four"],
    5: ["fifth", "5th", "5", "five"],
    6: ["sixth", "6th", "6", "six"],
}

POLITE_PREFIXES = [
    "can you ", "could you ", "would you ", "will you ", "please ", "pls ", "kindly ",
    "i want you to ", "i'd like you to ", "i would like you to ", "help me to ", "help me ",
    "i want to ", "i'd like to ", "i need to ", "i need you to ", "let's ", "lets ",
    "go ahead and ", "try to ", "now ", "also ", "and then ", "then ", "so ",
    "hi ", "hello ", "hey ", "yo ", "ok ", "okay ",
]


def _snip(text: str, limit: int = 70) -> str:
    t = norm_ws(text)
    if len(t) <= limit:
        return t
    return t[: limit - 1].rsplit(" ", 1)[0] + "…"


def _has_digit(text: str) -> bool:
    return bool(re.search(r"\d", text or ""))


def _clean_msg(text: str) -> str:
    t = norm_ws(text).lower()
    t = t.strip("\"'“”")
    t = re.sub(r"\s+", " ", t)
    changed = True
    rounds = 0
    while changed and rounds < 8:
        changed = False
        rounds += 1
        for pref in POLITE_PREFIXES:
            if t.startswith(pref) and len(t) > len(pref) + 1:
                t = t[len(pref):].strip()
                changed = True
    t = re.sub(r"[\s,]+(?:please|for me|thanks|thank you)$", "", t).strip()
    return t.rstrip("?.! ").strip()


def _msg(role: str, text: str, *, proposals: list[dict] | None = None, intent: str | None = None) -> dict:
    return {
        "id": new_id("msg_"),
        "role": role,
        "text": text,
        "at": iso(utcnow()),
        "proposals": proposals or [],
        "intent": intent,
    }


def _ops_proposal(description: str, ops: list[dict], *, effect: dict | None = None) -> dict:
    return {
        "edit_id": new_id("edt_"),
        "kind": "ops",
        "description": description[:200],
        "ops": ops,
        "template": None,
        "section_id": None,
        "status": "pending",
        "decided_at": None,
        "effect": effect or {},
    }


def _template_proposal(description: str, template: str, *, effect: dict | None = None) -> dict:
    return {
        "edit_id": new_id("edt_"),
        "kind": "template",
        "description": description[:200],
        "ops": [],
        "template": template,
        "section_id": None,
        "status": "pending",
        "decided_at": None,
        "effect": effect or {},
    }


def _regen_proposal(description: str, section_id: str, *, effect: dict | None = None) -> dict:
    return {
        "edit_id": new_id("edt_"),
        "kind": "regenerate_section",
        "description": description[:200],
        "ops": [],
        "template": None,
        "section_id": section_id,
        "status": "pending",
        "decided_at": None,
        "effect": effect or {},
    }


def pending_proposals(resume: GeneratedResume) -> list[dict]:
    out: list[dict] = []
    for m in resume.chat or []:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        for prop in m.get("proposals") or []:
            if isinstance(prop, dict) and prop.get("status", "pending") == "pending":
                out.append(prop)
    return out


def _profile_data(profile: Profile) -> dict:
    return ensure_profile_shape(profile.data)


def _profile_data_for(resume: GeneratedResume) -> dict:
    snap = resume.profile_snapshot or {}
    return ensure_profile_shape(snap) if snap else {}


def _job_reqs(resume: GeneratedResume) -> list[dict] | None:
    snap = resume.job_snapshot or {}
    reqs = [r for r in (snap.get("requirements") or []) if isinstance(r, dict)]
    return reqs or None


def _evaluation(resume: GeneratedResume, p: dict) -> dict | None:
    snap = resume.job_snapshot or None
    if not snap:
        return None
    reqs = [r for r in (snap.get("requirements") or []) if isinstance(r, dict)]
    if not reqs:
        return None
    return evaluate_requirements(reqs, p, extra_facts=resume.draft_only_facts or [])


def _words_effect(before: dict, after: dict) -> dict:
    wb = content_word_count(before)
    wa = content_word_count(after)
    return {"words_before": wb, "words_after": wa, "word_delta": wa - wb}


def _section_from_phrase(phrase: str | None) -> str | None:
    ph = norm(phrase or "")
    if not ph:
        return None
    for sid, kws in SECTION_KEYWORDS:
        for kw in kws:
            if word_in(ph, kw):
                return sid
    return None


def _section_label(content: dict, sid: str) -> str:
    sec = get_section(content, sid)
    if sec and sec.get("heading"):
        return str(sec.get("heading"))
    return SECTION_LABELS.get(sid, sid)


def _draft_skills(content: dict) -> list[str]:
    sec = get_section(content, "sec_skills") or {}
    names: list[str] = []
    for i in sec.get("items") or []:
        if isinstance(i, str) and i.strip():
            names.append(i.strip())
    for g in sec.get("groups") or []:
        for i in g.get("items") or []:
            if isinstance(i, str) and i.strip():
                names.append(i.strip())
    return names


def _find_profile_skill(p: dict, name: str) -> dict | None:
    target = canonical_skill(name) or norm(name)
    if not target:
        return None
    for s in p.get("skills") or []:
        n = s.get("name") or ""
        if canonical_skill(n) and canonical_skill(n) == target:
            return s
    tn = norm(name)
    for s in p.get("skills") or []:
        if norm(s.get("name")) == tn:
            return s
    return None


def _draft_skill_match(content: dict, phrase: str) -> str | None:
    target = canonical_skill(phrase) or norm(phrase)
    if not target:
        return None
    names = _draft_skills(content)
    for n in names:
        if canonical_skill(n) and canonical_skill(n) == target:
            return n
    for n in names:
        if norm(n) == norm(phrase):
            return n
    if len(content_words(phrase)) > 4:
        return None
    matches = [n for n in names if word_in(n, phrase) or word_in(phrase, n)]
    if len(matches) == 1:
        return matches[0]
    return None


def _draft_skill_set(content: dict) -> set[str]:
    return {canonical_skill(n) or norm(n) for n in _draft_skills(content)}


def _project_visible(content: dict, project_id: str | None) -> bool:
    if not project_id:
        return False
    sec = get_section(content, "sec_projects") or {}
    for e in sec.get("entries") or []:
        if isinstance(e, dict) and not e.get("hidden") and (e.get("profile_id") == project_id or e.get("id") == project_id):
            return True
    return False


def _match_project(text: str, projects: list[dict]) -> dict | None:
    t = norm(text)
    if not t or not projects:
        return None
    tw = set(content_words(t)) - GENERIC_ENTRY_WORDS
    scored: list[tuple[float, dict]] = []
    for pr in projects:
        if not isinstance(pr, dict):
            continue
        name = norm(pr.get("name") or "")
        if not name:
            continue
        if t == name:
            score = 100.0
        elif word_in(t, name) or word_in(name, t):
            score = 85.0 + min(len(name), 20) / 100.0
        else:
            nw_tokens = [w for w in tokens(name) if len(w) >= 2]
            if not nw_tokens:
                continue
            hits = sum(1 for w in nw_tokens if w in tw or any(x.startswith(w) and len(w) >= 4 for x in tw))
            if hits == 0:
                continue
            if hits == len(nw_tokens):
                score = 70.0 + hits
            elif hits >= 1 and (len(nw_tokens) <= 4 or hits >= 2):
                score = 30.0 + hits * 5 + len(name) / 1000.0
            else:
                continue
        scored.append((score, pr))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    if len(scored) == 1:
        return scored[0][1]
    if scored[0][0] >= scored[1][0] + 8:
        return scored[0][1]
    if scored[0][0] >= 85 and scored[1][0] < 85:
        return scored[0][1]
    return None


def _entry_label_for(section_id: str, entry: dict) -> str:
    if section_id == "sec_experience":
        label = " ".join(x for x in [entry.get("title", ""), entry.get("company", "")] if x)
    elif section_id == "sec_projects":
        label = entry.get("name", "")
    elif section_id == "sec_education":
        label = " ".join(x for x in [entry.get("degree", ""), entry.get("institution", "")] if x)
    elif section_id == "sec_certifications":
        label = " ".join(x for x in [entry.get("name", ""), entry.get("issuer", "")] if x)
    else:
        label = entry.get("name") or entry.get("text") or entry_display_line("", entry)
    return norm_ws(label) or "entry"


_STEM_SUFFIXES = (
    "ational", "ations", "ation", "ements", "ement", "ments", "ment", "ings", "ing",
    "ities", "ity", "ances", "ance", "ences", "ence", "ables", "able", "ibles", "ible",
    "ives", "ive", "ers", "er", "ied", "ies", "ed", "es", "s",
)


def _stem(tok: str) -> str:
    t = tok
    if len(t) > 4 and t.endswith("ies"):
        t = t[:-3] + "y"
    elif len(t) > 4 and t.endswith("ied"):
        t = t[:-3] + "y"
    for _ in range(2):
        changed = False
        for suf in _STEM_SUFFIXES:
            if len(t) - len(suf) >= 4 and t.endswith(suf):
                t = t[: -len(suf)]
                changed = True
                break
        if not changed:
            break
    return t


def _word_hit(text: str, word: str) -> bool:
    if not word or len(word) < 2:
        return False
    if word_in(text, word):
        return True
    ws = _stem(word)
    if len(ws) >= 3:
        for tok in tokens(text):
            if tok == word or _stem(tok) == ws:
                return True
    if len(word) >= 5:
        prefix = word[: max(4, len(word) - 2)]
        return any(tok.startswith(prefix) for tok in tokens(text))
    return False


def _match_entries(content: dict, phrase: str) -> tuple[tuple[str, dict, str] | None, list[tuple[str, dict, str]]]:
    ph = norm(phrase)
    pw = set(content_words(phrase)) - GENERIC_ENTRY_WORDS
    strong: list[tuple[str, dict, str]] = []
    weak: list[tuple[str, dict, str]] = []
    for sid in ("sec_projects", "sec_experience", "sec_education", "sec_certifications", "sec_achievements", "sec_additional"):
        sec = get_section(content, sid)
        if not sec or sec.get("hidden"):
            continue
        for e in sec.get("entries") or []:
            if not isinstance(e, dict) or e.get("hidden"):
                continue
            label = _entry_label_for(sid, e)
            nm = e.get("name") or e.get("title") or e.get("institution") or ""
            nm_n = norm(nm)
            lab_tokens = set(tokens(label))
            lab_sing = lab_tokens | {w[:-1] for w in lab_tokens if w.endswith("s") and len(w) > 3}
            if nm_n and (nm_n == ph or (len(nm_n) >= 4 and word_in(ph, nm_n))):
                strong.append((sid, e, label))
                continue
            if pw and pw.issubset(lab_sing):
                strong.append((sid, e, label))
                continue
            if pw and len(pw) >= 2 and sum(1 for w in pw if any(_word_hit(tok, w) for tok in lab_tokens)) >= 2:
                weak.append((sid, e, label))
    if strong:
        if len(strong) == 1:
            return strong[0], strong
        exact = [x for x in strong if norm(x[2]) == ph]
        if len(exact) == 1:
            return exact[0], strong
        return None, strong
    if len(weak) == 1:
        return weak[0], weak
    return None, weak


def _layout_pages(resume: GeneratedResume, content: dict | None = None) -> tuple[int, dict]:
    c = content if content is not None else (resume.content or {})
    try:
        layout = analyze_layout(c, resume.template, resume.format_options)
        pages = int(layout.get("pages") or 1)
        return max(1, pages), layout
    except Exception:
        words = content_word_count(c)
        pages = max(1, (words + 429) // 430)
        return pages, {"pages": None, "page_limit": 2, "overflow": pages > 2, "warning": None, "estimated": True}


def _template_names() -> str:
    from .content import TEMPLATE_ORDER

    return ", ".join(template_info(t)["name"] for t in TEMPLATE_ORDER)


def _help_text() -> str:
    return (
        "I can suggest edits to this resume using only facts from your profile — I never invent anything. Try:\n"
        "• \"Shorten to one page\"\n"
        "• \"Switch to the ATS Simple template\"\n"
        "• \"Add my Kafka project\"\n"
        "• \"Add Kafka to my skills\"\n"
        "• \"Move Education to the top\"\n"
        "• \"Remove the Certifications section\"\n"
        "• \"Rewrite my summary\"\n"
        "• \"Add a bullet about mentoring\"\n\n"
        "Anything I propose appears as a suggestion you can accept or reject before your resume changes."
    )


def _profile_context_text(p: dict) -> str:
    try:
        return __import__("json").dumps(p, default=str)[:5000]
    except Exception:
        return ""


def _structure_json(content: dict, p: dict) -> str:
    import json

    sections_out = []
    for s in content.get("sections") or []:
        if not isinstance(s, dict):
            continue
        item: dict = {"id": s.get("id"), "type": s.get("type"), "heading": s.get("heading"), "hidden": bool(s.get("hidden"))}
        if s.get("type") == "summary":
            item["text"] = s.get("text", "")
        elif s.get("type") == "skills":
            item["items"] = _draft_skills({"sections": [s]})
        else:
            entries = []
            for e in s.get("entries") or []:
                if not isinstance(e, dict):
                    continue
                ent = {"id": e.get("id"), "profile_id": e.get("profile_id"), "label": _entry_label_for(str(s.get("id") or ""), e), "hidden": bool(e.get("hidden"))}
                if e.get("bullets"):
                    ent["bullets"] = [{"id": b.get("id"), "text": b.get("text")} for b in e.get("bullets") or [] if isinstance(b, dict)]
                entries.append(ent)
            item["entries"] = entries
        sections_out.append(item)
    payload = {
        "sections": sections_out,
        "profile_projects": [{"id": pr.get("id"), "name": pr.get("name")} for pr in p.get("projects") or [] if isinstance(pr, dict)],
        "profile_skills": [{"name": sk.get("name")} for sk in p.get("skills") or [] if isinstance(sk, dict)],
        "profile_experience": [{"id": ex.get("id"), "title": ex.get("title"), "company": ex.get("company")} for ex in p.get("experience") or [] if isinstance(ex, dict)],
    }
    return json.dumps(payload, default=str)[:6000]


def _resume_context_text(content: dict) -> str:
    return content_text(content)[:7000]
