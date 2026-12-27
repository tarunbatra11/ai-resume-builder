from __future__ import annotations

import math
import re

from .content import content_text, get_section, iter_bullets, iter_sections, template_info
from .generator import _section_has_visible_content
from .textutil import norm, norm_ws, tokens

RULE_VERSION = "2026.1"
MAX_POINTS = 10

ACTION_VERBS = {
    "accelerated", "achieved", "administered", "advised", "analyzed", "analysed", "architected", "assessed", "audited",
    "automated", "boosted", "budgeted", "built", "calculated", "centralized", "championed", "coached", "collaborated",
    "collected", "communicated", "completed", "configured", "consolidated", "constructed", "converted", "coordinated",
    "created", "cut", "decreased", "defined", "delivered", "deployed", "designed", "detected", "determined", "developed",
    "diagnosed", "directed", "discovered", "documented", "doubled", "drafted", "drove", "earned", "eliminated",
    "enabled", "engineered", "enhanced", "established", "estimated", "evaluated", "examined", "executed", "expanded",
    "facilitated", "forecasted", "formulated", "founded", "generated", "grew", "guided", "handled", "headed",
    "identified", "implemented", "improved", "increased", "influenced", "initiated", "innovated", "inspected",
    "installed", "instituted", "integrated", "introduced", "investigated", "launched", "led", "leveraged", "maintained",
    "managed", "marketed", "maximized", "measured", "mentored", "migrated", "minimized", "modeled", "moderated",
    "modernized", "monitored", "negotiated", "obtained", "optimized", "optimised", "orchestrated", "organized",
    "overhauled", "oversaw", "owned", "partnered", "performed", "pioneered", "planned", "prepared", "presented",
    "prioritized", "processed", "produced", "programmed", "projected", "promoted", "proposed", "protected", "provided",
    "published", "raised", "ran", "rebuilt", "recommended", "reconciled", "recorded", "recruited", "reduced",
    "redesigned", "reengineered", "refactored", "released", "removed", "reorganized", "reported", " researched",
    "researched", "resolved", "restored", "restructured", "revamped", "reviewed", "revised", "saved", "scaled",
    "scheduled", "scripted", "secured", "selected", "semi", "shipped", "simplified", "solved", "sourced", "sparked",
    "spearheaded", "standardized", "steered", "streamlined", "strengthened", "structured", "studied", "submitted",
    "supervised", "supported", "surpassed", "sustained", "synthesized", "tested", "tracked", "trained", "transformed",
    "translated", "tripled", "troubleshot", "unified", "upgraded", "validated", "verified", "won", "wrote",
}
QUANTIFIED_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:%|percent|percent\b|x\b|×|k\b|m\b|bn\b|b\b|ms\b|s\b|sec\b|seconds\b|minutes\b|hours\b|days\b|weeks\b|months\b|years\b|users?\b|customers?\b|clients?\b|people\b|engineers?\b|records?\b|requests?\b|events?\b|transactions?\b|dollars?\b|inr\b|usd\b|orders?\b|leads?\b|reports?\b|stores?\b|countries?\b|cities\b|teams?\b|members?\b|projects?\b|tests?\b|services?\b|microservices?\b|nodes?\b|partitions?\b))|(\$\s?\d)|(₹\s?\d)|(\b\d{1,3}(,\d{3})+\b)|(\bfrom\s+\d+\s+to\s+\d+)",
    re.IGNORECASE,
)
STANDARD_HEADINGS = {
    "summary": {"summary", "professional summary", "career summary", "profile", "objective", "career objective", "about", "about me"},
    "experience": {"experience", "work experience", "professional experience", "employment", "employment history", "work history", "relevant experience"},
    "projects": {"projects", "personal projects", "selected projects", "academic projects", "key projects"},
    "education": {"education", "academic background", "academics", "education & training", "education and training"},
    "skills": {"skills", "technical skills", "core skills", "key skills", "skills & tools", "skills and tools", "technologies", "core competencies", "technical proficiencies"},
    "certifications": {"certifications", "licenses & certifications", "licenses and certifications", "certificates", "certification", "licenses"},
    "achievements": {"achievements", "awards", "honors & awards", "honours & awards", "accomplishments", "awards & achievements", "achievements & awards"},
    "additional": {"additional information", "languages", "volunteering", "volunteer experience", "publications", "patents", "extracurricular activities", "activities", "interests", "competitive programming", "other information"},
}
WEAK_STARTS = {"responsible", "worked", "helped", "assisted", "involved", "participated", "duties", "tasked", "was", "were", "did", "handled", "part"}
FIRST_PERSON_RE = re.compile(r"\b(i|me|my|mine|we|our)\b", re.IGNORECASE)


def _check(cid: str, label: str, *, required: bool = False) -> dict:
    return {
        "id": cid,
        "label": label,
        "status": "not_applicable",
        "points": 0,
        "max_points": MAX_POINTS,
        "applicable": False,
        "required": required,
        "feedback": "",
        "action": None,
    }


def _set(c: dict, status: str, feedback: str, points: int | None = None, action: dict | None = None) -> dict:
    c["status"] = status
    if status == "not_applicable":
        c["applicable"] = False
        c["points"] = 0
    else:
        c["applicable"] = True
        c["points"] = points if points is not None else {"pass": MAX_POINTS, "partial": MAX_POINTS // 2, "fail": 0}[status]
    c["feedback"] = feedback
    c["action"] = action
    return c


def _entry_bullet_texts(content: dict, stype: str | None = None) -> list[str]:
    out = []
    for b in iter_bullets(content):
        if stype and b["section_type"] != stype:
            continue
        if norm_ws(b["text"]):
            out.append(norm_ws(b["text"]))
    return out


def _visible_entries(content: dict, section_id: str) -> list[dict]:
    sec = get_section(content, section_id)
    if not sec:
        return []
    return [e for e in (sec.get("entries") or []) if isinstance(e, dict) and not e.get("hidden")]


def _check_contact(content: dict) -> dict:
    c = _check("contact", "Contact details", required=True)
    contact = content.get("contact") or {}
    vis = contact.get("visible") or {}
    name = norm_ws(contact.get("name", ""))
    email = contact.get("email", "") if vis.get("email", True) is not False else ""
    phone = contact.get("phone", "") if vis.get("phone", True) is not False else ""
    links = [l for l in contact.get("links") or [] if l.get("url")]
    for k in ("linkedin", "github", "portfolio", "website"):
        if contact.get(k) and vis.get(k, True) is not False:
            links.append({"url": contact[k]})
    email_ok = bool(re.match(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$", email.strip())) if email else False
    phone_ok = bool(re.search(r"[\d][\d\s\-().]{5,}\d", phone)) if phone else False
    if name and (email_ok or phone_ok):
        return _set(c, "pass", "Name and at least one reliable contact method are present.")
    if name and (email or phone or links):
        return _set(c, "partial", "A name is present, but the email or phone number looks incomplete. Recruiters need at least one reliable way to reach you.")
    if name or email or phone:
        return _set(c, "fail", "Contact details are incomplete. Add your full name, email address or phone number in your profile.")
    return _set(c, "fail", "No contact details are set. Add your name, email address and phone number so employers can reach you.")


def _check_summary(content: dict) -> dict:
    c = _check("summary", "Professional summary", required=True)
    sec = get_section(content, "summary")
    text = norm_ws(sec.get("text", "")) if sec else ""
    if not text:
        return _set(c, "fail", "There is no professional summary. Add a short profile summary or let the summary be generated from your profile.")
    words = len(tokens(text))
    if 15 <= words <= 90:
        return _set(c, "pass", "The summary is a focused length (15–90 words).")
    if words < 15:
        return _set(c, "partial", f"The summary is very short ({words} words). Make it at least one or two complete sentences that say what you do.")
    if words <= 130:
        return _set(c, "partial", f"The summary is a little long ({words} words). Tighten it to 3–4 lines.")
    return _set(c, "fail", f"The summary is far too long ({words} words). Keep it to a few lines so the rest of the resume gets attention.")


def _check_experience_dates(content: dict) -> dict:
    c = _check("experience_dates", "Experience entries have titles, employers and dates")
    entries = _visible_entries(content, "sec_experience")
    if not entries:
        return _set(c, "not_applicable", "No experience entries in this resume.")
    complete = 0
    missing = []
    for e in entries:
        has_role = bool(norm_ws(e.get("title", "")) and norm_ws(e.get("company", "")))
        has_dates = bool(norm_ws(e.get("start_date", "")) or norm_ws(e.get("dates", ""))) and (bool(norm_ws(e.get("end_date", ""))) or bool(e.get("current")))
        if has_role and has_dates:
            complete += 1
        else:
            missing.append(e.get("title") or e.get("company") or "Untitled role")
    if complete == len(entries):
        return _set(c, "pass", "Every role has a title, employer and a complete date range.")
    if complete >= 1:
        return _set(c, "partial", f"{len(entries) - complete} role(s) are missing a title, employer or dates: {', '.join(missing[:3])}.")
    return _set(c, "fail", "No role has both an employer/title and a complete date range. Add start and end dates (or mark the role as current).")


def _check_experience_bullets(content: dict) -> dict:
    c = _check("experience_bullets", "Experience is described in focused bullet points")
    entries = _visible_entries(content, "sec_experience")
    if not entries:
        return _set(c, "not_applicable", "No experience entries in this resume.")
    with_bullets = [e for e in entries if len([b for b in (e.get("bullets") or []) if norm_ws(b.get("text", ""))]) > 0]
    total_bullets = sum(len([b for b in (e.get("bullets") or []) if norm_ws(b.get("text", ""))]) for e in entries)
    if len(with_bullets) == len(entries) and total_bullets >= len(entries) * 2:
        return _set(c, "pass", "Every role uses bullet points with enough detail.")
    if len(with_bullets) == len(entries):
        return _set(c, "partial", "Every role has bullets, but some have only one. Aim for 2–4 focused bullets per role.")
    if with_bullets:
        return _set(c, "partial", f"{len(entries) - len(with_bullets)} role(s) have no bullet points.")
    return _set(c, "fail", "No role has any bullet points. Describe your work in short bullet points.")


def _check_action_verbs(content: dict) -> dict:
    c = _check("action_verbs", "Bullets start with strong action verbs")
    bullets = _entry_bullet_texts(content)
    if not bullets:
        return _set(c, "not_applicable", "No bullets to review.")
    strong = 0
    weak = []
    for b in bullets:
        first = norm_ws(b).split()[0].strip(",.:;").lower() if norm_ws(b) else ""
        if first in ACTION_VERBS:
            strong += 1
        else:
            weak.append(first)
    ratio = strong / len(bullets)
    if ratio >= 0.7:
        return _set(c, "pass", f"{strong} of {len(bullets)} bullets start with an action verb.")
    if ratio >= 0.4:
        return _set(c, "partial", f"Only {strong} of {len(bullets)} bullets start with a strong action verb. Rewrite bullets that begin with weak phrases (e.g. 'Responsible for', 'Worked on').")
    return _set(c, "fail", "Most bullets do not start with an action verb. Start each bullet with what you did (Built, Led, Automated, Improved…).")


def _check_quantified(content: dict) -> dict:
    c = _check("quantified_impact", "Achievements include measurable results")
    bullets = _entry_bullet_texts(content)
    extras = []
    for e in _visible_entries(content, "sec_achievements"):
        if norm_ws(e.get("text", "")):
            extras.append(norm_ws(e["text"]))
    items = bullets + extras
    if not items:
        return _set(c, "not_applicable", "No experience, project or achievement bullets to review.")
    quantified = [t for t in items if QUANTIFIED_RE.search(t)]
    ratio = len(quantified) / len(items)
    if quantified and (ratio >= 0.25 or len(quantified) >= 2):
        return _set(c, "pass", f"{len(quantified)} of {len(items)} bullets include a number, percentage or scale.")
    if quantified:
        return _set(c, "partial", "Only one bullet includes a measurable result. Add scale or outcomes where your profile has real numbers (users, volume, time saved, percentage improvement).")
    return _set(c, "fail", "No bullet includes a measurable result. Where you know real numbers from your profile (volume, users, time saved, percentage), add them.")


def _check_skills(content: dict) -> dict:
    c = _check("skills", "Skills section is present and readable")
    sec = get_section(content, "skills")
    items = []
    if sec:
        for it in sec.get("items") or []:
            if isinstance(it, str) and norm_ws(it):
                items.append(it)
        for g in sec.get("groups") or []:
            for it in g.get("items") or []:
                if isinstance(it, str) and norm_ws(it):
                    items.append(it)
    unique = list(dict.fromkeys(norm(x) for x in items))
    if len(unique) >= 3:
        return _set(c, "pass", f"The skills section lists {len(unique)} skills.")
    if unique:
        return _set(c, "partial", "Only one or two skills are listed. Add the tools and technologies you actually use in your profile.")
    return _set(c, "fail", "There is no skills section. Add the skills from your profile so recruiters and ATS can find them.")


def _check_education(content: dict) -> dict:
    c = _check("education", "Education is complete")
    entries = _visible_entries(content, "sec_education")
    if not entries:
        return _set(c, "fail", "No education is listed. Add your degree, diploma, certification or in-progress study in your profile.")
    complete = 0
    for e in entries:
        has_inst = bool(norm_ws(e.get("institution", "")))
        has_qual = bool(norm_ws(e.get("degree", "")))
        has_date = bool(norm_ws(e.get("dates", "")) or norm_ws(e.get("end_date", "")) or e.get("current"))
        if has_inst and has_qual and has_date:
            complete += 1
    if complete == len(entries):
        return _set(c, "pass", "Education entries include institution, qualification and dates.")
    if complete >= 1:
        return _set(c, "partial", "Some education entries are missing an institution, qualification or dates.")
    return _set(c, "fail", "Education entries are missing key details (institution, qualification or dates).")


def _check_length(content: dict) -> dict:
    c = _check("length", "Resume length is easy to scan", required=True)
    text = content_text(content)
    words = len(tokens(text))
    if words == 0:
        return _set(c, "fail", "The resume has no content.")
    if 160 <= words <= 850:
        return _set(c, "pass", f"About {words} words — a comfortable one-to-two page resume.")
    if words < 160:
        return _set(c, "partial", f"Only about {words} words. Add more relevant detail from your profile if you have it.")
    if words <= 1000:
        return _set(c, "partial", f"About {words} words — close to two pages. Trim repeated or lower-value bullets to keep it tight.")
    action = None
    return _set(c, "fail", f"About {words} words is more than two pages. Shorten bullets or remove older, less relevant items.", action=action)


def _check_ats(content: dict, template: str) -> dict:
    c = _check("ats", "ATS-friendly structure", required=True)
    tinfo = template_info(template)
    sections = [s for s in iter_sections(content) if _section_has_visible_content(s)]
    if not sections:
        return _set(c, "fail", "There are no visible sections to check.")
    standard = 0
    for s in sections:
        st = s.get("type", "")
        heading = norm(s.get("heading", ""))
        if heading in STANDARD_HEADINGS.get(st, set()):
            standard += 1
    ratio = standard / len(sections)
    # Unknown/extra section types with clear headings count as standard
    if not tinfo.get("ats_friendly", True):
        return _set(
            c, "partial",
            "This template uses a decorative header band that some applicant tracking systems parse poorly. The single-column structure is readable, but choose an ATS-friendly template for strict systems.",
            action={"type": "set_template", "template": "ats_simple", "label": "Switch to ATS Simple"},
        )
    if ratio >= 0.7:
        return _set(c, "pass", "Standard headings, single column and text-based layout — friendly to applicant tracking systems.")
    return _set(c, "partial", "Some section headings are non-standard. Standard headings (Summary, Experience, Education, Skills) help ATS parse your resume.")


def evaluate_quality(content: dict, template: str | None = None) -> dict:
    """Score resume content against the ten Resume Quality checks (rule version 2026.1)."""
    content = content or {}
    template = template or content.get("template") or "classic"
    if not [s for s in iter_sections(content) if _section_has_visible_content(s)]:
        return {
            "kind": "quality",
            "rule_version": RULE_VERSION,
            "status": "unable_to_score",
            "score": None,
            "label": "Unable to score",
            "earned": 0,
            "possible": 0,
            "applicable_count": 0,
            "passed": 0,
            "partial": 0,
            "failed": 0,
            "not_applicable": 10,
            "checks": [],
            "suggestions": [],
            "note": "This resume has no readable content to review. Add details to your profile or restore content and try again.",
        }
    checks = [
        _check_contact(content),
        _check_summary(content),
        _check_experience_dates(content),
        _check_experience_bullets(content),
        _check_action_verbs(content),
        _check_quantified(content),
        _check_skills(content),
        _check_education(content),
        _check_length(content),
        _check_ats(content, template),
    ]
    required_missing = [c for c in checks if c["required"] and not c["applicable"]]
    if required_missing:
        return {
            "kind": "quality",
            "rule_version": RULE_VERSION,
            "status": "review_incomplete",
            "score": None,
            "label": "Review incomplete",
            "earned": 0,
            "possible": 0,
            "applicable_count": sum(1 for c in checks if c["applicable"]),
            "passed": 0,
            "partial": 0,
            "failed": 0,
            "not_applicable": sum(1 for c in checks if not c["applicable"]),
            "checks": checks,
            "suggestions": [],
            "note": "A required check could not be completed, so no score is shown. Complete the missing details and review again.",
        }
    applicable = [c for c in checks if c["applicable"]]
    earned = sum(c["points"] for c in applicable)
    possible = MAX_POINTS * len(applicable)
    raw = earned / possible * 100 if possible else 0
    score = int(math.floor(raw + 0.5))
    passed = sum(1 for c in applicable if c["status"] == "pass")
    partial = sum(1 for c in applicable if c["status"] == "partial")
    failed = sum(1 for c in applicable if c["status"] == "fail")
    suggestions = []
    for c in checks:
        if c["status"] in ("partial", "fail"):
            suggestions.append({
                "id": f"q_{c['id']}",
                "source": "quality",
                "check_id": c["id"],
                "title": c["label"],
                "text": c["feedback"],
                "severity": "high" if c["status"] == "fail" else "medium",
                "action": c.get("action"),
            })
    return {
        "kind": "quality",
        "rule_version": RULE_VERSION,
        "status": "scored",
        "score": score,
        "label": f"{score} / 100",
        "earned": earned,
        "possible": possible,
        "applicable_count": len(applicable),
        "passed": passed,
        "partial": partial,
        "failed": failed,
        "not_applicable": len(checks) - len(applicable),
        "checks": checks,
        "suggestions": suggestions,
        "note": f"{passed} passed, {partial} partial, {failed} failed across {len(applicable)} applicable checks (rule version {RULE_VERSION}).",
    }
