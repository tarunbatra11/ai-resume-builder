from __future__ import annotations

import re

from .content import (
    DEFAULT_TEMPLATE,
    get_section,
    iter_bullets,
    iter_sections,
    resolve_template,
)
from .profile_store import (
    ADDITIONAL_LISTS,
    derived_short_summary,
    ensure_profile_shape,
    format_profile_date_range,
    profile_has_usable_content,
)
from .textutil import (
    canonical_skill,
    clean_bullet,
    content_words,
    is_duplicate_text,
    norm,
    norm_ws,
    parse_single_date,
    skill_display_name,
    tokens,
    word_in,
)
from .job_analysis import total_experience_months
from .merge import degree_level

SECTION_IDS = [
    "sec_summary",
    "sec_experience",
    "sec_projects",
    "sec_education",
    "sec_skills",
    "sec_certifications",
    "sec_achievements",
    "sec_additional",
]
HEADINGS = {
    "summary": "Professional Summary",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "skills": "Skills",
    "certifications": "Certifications",
    "achievements": "Achievements",
    "additional": "Additional Information",
}
ADDITIONAL_LABELS = {
    "publications": "Publications",
    "patents": "Patents",
    "languages": "Languages",
    "volunteering": "Volunteering",
    "extracurricular": "Extracurricular Activities",
    "competitive_programming": "Competitive Programming",
    "other": "Other",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def is_early_career(profile: dict) -> bool:
    p = ensure_profile_shape(profile)
    months = total_experience_months(p)
    if not p.get("experience"):
        return True
    if months and months < 24:
        return True
    if months == 0:
        # Undated experience entries: still early career when education is in progress or just finished
        return any(e.get("current") or e.get("expected") for e in p.get("education", []))
    return False


def _latest_month(entry: dict) -> int:
    s = parse_single_date(entry.get("end_date", "") or "") if not entry.get("current") else None
    st = parse_single_date(entry.get("start_date", "") or "")
    if entry.get("current"):
        return 999999
    if s:
        return s[0] * 12 + ((s[1] or 12) - 1)
    if st:
        return st[0] * 12 + ((st[1] or 12) - 1)
    return -1


def _recency_key(index: int, entry: dict) -> tuple:
    return (-_latest_month(entry), index)


def _job_weights(requirements: list[dict] | None) -> list[str]:
    """Terms that matter for this job, used only for ordering bullets/skills (never for adding facts)."""
    terms: list[str] = []
    from .job_analysis import _requirement_aliases

    for req in requirements or []:
        if req.get("excluded"):
            continue
        for canon in (req.get("all_of") or []) + (req.get("any_of") or []):
            for a in _requirement_aliases(req, canon):
                if a and len(a) > 1:
                    terms.append(a)
        for w in content_words(req.get("text", "")):
            if len(w) > 2 and w not in {"experience", "years", "knowledge", "strong", "working", "required", "preferred", "must", "have", "with", "using"}:
                terms.append(w)
    return list(dict.fromkeys(terms))


def _score_text(text: str, weights: list[str]) -> int:
    if not text or not weights:
        return 0
    low = text.lower()
    score = 0
    for w in weights:
        wl = w.lower()
        if len(wl) < 2:
            continue
        if " " in wl:
            if wl in low:
                score += 2
        elif re.search(r"(?<![a-z0-9])" + re.escape(wl) + r"(?![a-z0-9])", low):
            score += 2
    return score


def _ordered_bullet_texts(texts: list[str], weights: list[str], cap: int) -> list[tuple[int, str]]:
    cleaned: list[tuple[int, str]] = []
    for i, t in enumerate(texts):
        c = clean_bullet(str(t or ""))
        if c:
            cleaned.append((i, c))
    if weights:
        indexed = sorted(enumerate(cleaned), key=lambda pair: (-_score_text(pair[1][1], weights), pair[1][0]))
        ordered = [pair[1] for pair in indexed]
    else:
        ordered = cleaned
    return ordered[:cap] if cap else ordered


def _dedupe_bullets(bullets: list[dict]) -> list[dict]:
    out: list[dict] = []
    for b in bullets:
        if any(is_duplicate_text(b["text"], x["text"], threshold=0.88) for x in out):
            continue
        out.append(b)
    return out


def _experience_bullets(e: dict, weights: list[str], cap: int) -> list[dict]:
    eid = e.get("id", "")
    raw: list[tuple[str, str]] = []
    for field in ("responsibilities", "contributions", "achievements", "business_impact"):
        for i, t in enumerate(e.get(field) or []):
            raw.append((f"experience:{eid}:{field}:{i}", str(t or "")))
    ordered = _ordered_bullet_texts([t for _, t in raw], weights, cap)
    # map back to evidence refs (best effort by text equality/normalized text)
    ref_by_text = {norm_ws(t).lower(): ref for ref, t in raw if norm_ws(t)}
    bullets = []
    for n, (_, text) in enumerate(ordered):
        ref = ref_by_text.get(norm_ws(text).lower(), f"experience:{eid}")
        bullets.append({"id": f"b_exp_{eid}_{n}", "text": text, "evidence": [ref]})
    return _dedupe_bullets(bullets)


def _project_bullets(p: dict, weights: list[str], cap: int) -> list[dict]:
    pid = p.get("id", "")
    raw: list[tuple[str, str]] = []
    for field in ("description", "problem", "contribution", "challenges", "solution", "results"):
        val = p.get(field)
        if isinstance(val, str) and norm_ws(val):
            raw.append((f"project:{pid}:{field}", val))
    ordered = _ordered_bullet_texts([t for _, t in raw], weights, cap)
    ref_by_text = {norm_ws(t).lower(): ref for ref, t in raw if norm_ws(t)}
    bullets = []
    for n, (_, text) in enumerate(ordered):
        ref = ref_by_text.get(norm_ws(text).lower(), f"project:{pid}")
        bullets.append({"id": f"b_prj_{pid}_{n}", "text": text, "evidence": [ref]})
    return _dedupe_bullets(bullets)


# ---------------------------------------------------------------------------
# Entry builders
# ---------------------------------------------------------------------------


def experience_entry(e: dict, *, weights: list[str] | None = None, bullet_cap: int = 4) -> dict:
    return {
        "id": e["id"],
        "profile_id": e["id"],
        "title": e.get("title", ""),
        "company": e.get("company", ""),
        "employment_type": e.get("employment_type", ""),
        "location": e.get("location", ""),
        "start_date": e.get("start_date", ""),
        "end_date": e.get("end_date", ""),
        "current": bool(e.get("current")),
        "dates": format_profile_date_range(e.get("start_date", ""), e.get("end_date", ""), bool(e.get("current"))),
        "bullets": _experience_bullets(e, weights or [], bullet_cap),
        "tools": list(e.get("tools") or []),
        "hidden": False,
    }


def project_entry(p: dict, *, weights: list[str] | None = None, bullet_cap: int = 3) -> dict:
    return {
        "id": p["id"],
        "profile_id": p["id"],
        "name": p.get("name", ""),
        "organization": p.get("organization", ""),
        "context": p.get("organization", ""),
        "start_date": p.get("start_date", ""),
        "end_date": p.get("end_date", ""),
        "current": bool(p.get("current")),
        "dates": format_profile_date_range(p.get("start_date", ""), p.get("end_date", ""), bool(p.get("current"))),
        "link": p.get("link", ""),
        "bullets": _project_bullets(p, weights or [], bullet_cap),
        "tools": list(p.get("tools") or []),
        "hidden": False,
    }


def education_entry(e: dict) -> dict:
    degree = " ".join(x for x in [e.get("degree", ""), e.get("field", "")] if x)
    end_label = e.get("end_date", "")
    dates = format_profile_date_range(e.get("start_date", ""), end_label, bool(e.get("current")) and not e.get("expected"))
    if e.get("expected") and not e.get("current"):
        exp = parse_single_date(end_label)
        if exp:
            dates = (dates + " (expected)").strip()
    return {
        "id": e["id"],
        "profile_id": e["id"],
        "institution": e.get("institution", ""),
        "degree": degree,
        "field": e.get("field", ""),
        "dates": dates,
        "grade": e.get("grade", ""),
        "details": [clean_bullet(str(a)) for a in (e.get("achievements") or []) if norm_ws(str(a))],
        "evidence": [f"education:{e['id']}"],
        "hidden": False,
    }


def certification_entry(c: dict) -> dict:
    issue = c.get("issue_date", "")
    exp = c.get("expiration_date", "")
    dates = format_profile_date_range(issue, exp, False) if (issue or exp) else ""
    return {
        "id": c["id"],
        "profile_id": c["id"],
        "name": c.get("name", ""),
        "issuer": c.get("issuer", ""),
        "dates": dates,
        "url": c.get("credential_url", ""),
        "evidence": [f"certification:{c['id']}"],
        "hidden": False,
    }


def achievement_entry(a: dict) -> dict:
    name = norm_ws(a.get("name", ""))
    desc = norm_ws(a.get("description", ""))
    if name and desc:
        text = f"{name}: {desc}"
    else:
        text = name or desc
    extra = [norm_ws(str(a.get(k, ""))) for k in ("result", "scale", "time_period") if norm_ws(str(a.get(k, "")))]
    if extra and extra[0].lower() not in text.lower():
        text = text + (": " if text and not text.endswith(".") else " ") + "; ".join(extra)
    return {
        "id": a["id"],
        "profile_id": a["id"],
        "name": name,
        "text": text[:600],
        "evidence": [f"achievement:{a['id']}"],
        "hidden": False,
    }


def additional_entries(profile: dict, exclude: set[str]) -> list[dict]:
    p = ensure_profile_shape(profile)
    entries: list[dict] = []
    for lst in ADDITIONAL_LISTS:
        items = []
        for it in p["additional"].get(lst, []) or []:
            ref = f"additional:{lst}:{it.get('id', '')}"
            if ref in exclude:
                continue
            label = norm_ws(it.get("name", ""))
            desc = norm_ws(it.get("description", ""))
            date = norm_ws(it.get("date", ""))
            issuer = norm_ws(it.get("issuer", ""))
            prof = norm_ws(it.get("proficiency", ""))
            if lst == "languages" and label:
                piece = label + (f" ({prof})" if prof else "")
            else:
                piece = label or desc
                if label and desc:
                    piece = f"{label} — {desc}"
                if issuer:
                    piece += f", {issuer}"
                if date:
                    piece += f" ({date})" if not piece.endswith(")") else f", {date})"
            if piece.strip():
                items.append(piece.strip())
        if items:
            label = ADDITIONAL_LABELS.get(lst, lst.replace("_", " ").title())
            entries.append({
                "id": f"add_{lst}",
                "profile_id": None,
                "label": label,
                "text": f"{label}: " + "; ".join(items),
                "items": items,
                "evidence": [f"additional:{lst}"],
                "hidden": False,
            })
    return entries


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


def _norm_selection(selection: dict | None) -> tuple[list[str], set[str]]:
    selection = selection or {}
    inc = [s for s in (selection.get("include") or []) if isinstance(s, str)]
    exc = {s for s in (selection.get("exclude") or []) if isinstance(s, str)}
    return inc, exc


def select_projects(
    profile: dict,
    *,
    early: bool,
    kind: str,
    weights: list[str] | None = None,
    requirements: list[dict] | None = None,
    evaluation: dict | None = None,
    selection: dict | None = None,
    has_job: bool = False,
) -> tuple[list[dict], list[str]]:
    """Choose which projects to show. General resumes keep the newest 2 (3 for early-career);
    tailored resumes prioritise projects that support the posting's requirements."""
    p = ensure_profile_shape(profile)
    include, exclude = _norm_selection(selection)
    projects = [(i, pr) for i, pr in enumerate(p.get("projects", [])) if f"project:{pr['id']}" not in exclude]
    forced = [pr for _, pr in projects if f"project:{pr['id']}" in include]
    rest = [(i, pr) for i, pr in projects if f"project:{pr['id']}" not in include]
    by_recent = sorted(rest, key=lambda pair: _recency_key(pair[0], pair[1]))
    chosen: list[dict] = list(forced)
    reasons: dict[str, str] = {pr["id"]: "pinned by you" for pr in forced}

    cap = 3 if early else 2
    if kind == "tailored" and has_job:
        # Relevance score from evaluation evidence + keyword overlap
        ref_weight: dict[str, float] = {}
        if evaluation:
            for r in evaluation.get("requirements", []) or []:
                w = float(r.get("weight") or (2 if r.get("priority") == "required" else 1))
                mult = 1.0 if r.get("status") == "full" else (0.5 if r.get("status") == "partial" else 0.0)
                if mult <= 0:
                    continue
                for ev in r.get("evidence", []) or []:
                    ref = ev.get("ref", "")
                    if ref.startswith("project:"):
                        pid = ref.split(":")[1]
                        ref_weight[pid] = ref_weight.get(pid, 0.0) + w * mult
        scored = []
        for idx, pr in rest:
            pe = pr.get("id")
            rel = ref_weight.get(pe, 0.0) * 10
            text = " ".join(str(x) for x in [pr.get("name", ""), pr.get("description", ""), pr.get("solution", ""), *(pr.get("tools") or [])])
            rel += _score_text(text, weights or [])
            scored.append((rel, _recency_key(idx, pr), pr))
        scored.sort(key=lambda x: (-x[0], x[1]))
        if scored and any(x[0] > 0 for x in scored):
            cap_tailored = 3
            for rel, _, pr in scored:
                if len(chosen) >= cap_tailored:
                    break
                if rel > 0:
                    chosen.append(pr)
                    reasons[pr["id"]] = "selected for this job"
            # Fill remaining slots with newest projects if there are few relevant ones
            for rel, _, pr in scored:
                if len(chosen) >= cap_tailored:
                    break
                if pr not in chosen:
                    chosen.append(pr)
                    reasons[pr["id"]] = "recent"
        else:
            for _, pr in by_recent[:cap]:
                if len(chosen) < 3:
                    chosen.append(pr)
                    reasons[pr["id"]] = "recent"
    else:
        cap = cap if kind != "tailored" else 3
        for _, pr in by_recent:
            if len(chosen) >= cap:
                break
            chosen.append(pr)
            reasons[pr["id"]] = "recent"
    omitted = [pr["id"] for _, pr in projects if pr not in chosen]
    return chosen, omitted


def _skills_list(profile: dict, requirements: list[dict] | None, exclude: set[str]) -> list[str]:
    p = ensure_profile_shape(profile)
    skills = [s for s in p.get("skills", []) if f"skill:{s['id']}" not in exclude]
    if not requirements:
        return [s.get("name", "") for s in skills if norm_ws(s.get("name", ""))]
    priority: list[str] = []
    from .job_analysis import _requirement_aliases

    for req in requirements:
        if req.get("excluded"):
            continue
        for canon in (req.get("all_of") or []) + (req.get("any_of") or []):
            if canon not in priority:
                priority.append(canon)
    remaining = []
    seen = set()
    for canon in priority:
        for s in skills:
            if canonical_skill(s.get("name")) == canon and s["id"] not in seen:
                remaining.append(s.get("name", ""))
                seen.add(s["id"])
    # keep topically relevant wording: if the posting uses a specific surface term, still show the user's skill name
    ordered = remaining + [s.get("name", "") for s in skills if s["id"] not in seen and norm_ws(s.get("name", ""))]
    return list(dict.fromkeys(ordered))


def _summary_text(profile: dict, *, requirements: list[dict] | None = None, matched_skill_names: list[str] | None = None, kind: str = "general") -> tuple[str, list[str]]:
    p = ensure_profile_shape(profile)
    summary = norm_ws(p["personal"].get("summary", ""))
    evidence: list[str] = []
    if summary:
        evidence = ["personal:summary"]
    else:
        summary = derived_short_summary(p)
        if p["personal"].get("headline"):
            evidence.append("personal:headline")
        elif p.get("experience"):
            evidence.append(f"experience:{p['experience'][0]['id']}")
    if kind == "tailored" and matched_skill_names:
        present = [s for s in matched_skill_names if s]
        if present and not any(word_in(summary, s) for s in present[:2]):
            extra = "Relevant skills: " + ", ".join(present[:6]) + "."
            summary = (summary.rstrip() + " " + extra).strip() if summary else extra
            if not evidence:
                evidence = ["personal:summary"]
    return summary[:900], evidence


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------


def build_summary_section(profile: dict, *, requirements: list[dict] | None = None, matched_skill_names: list[str] | None = None, kind: str = "general") -> dict:
    text, evidence = _summary_text(profile, requirements=requirements, matched_skill_names=matched_skill_names, kind=kind)
    return {"id": "sec_summary", "type": "summary", "heading": HEADINGS["summary"], "text": text, "evidence": evidence, "hidden": False}


def build_experience_section(profile: dict, *, exclude: set[str], weights: list[str], bullet_cap: int) -> dict:
    p = ensure_profile_shape(profile)
    entries = []
    for e in p.get("experience", []):
        if f"experience:{e['id']}" in exclude:
            continue
        entries.append(experience_entry(e, weights=weights, bullet_cap=bullet_cap))
    # Sort: current first, then most recent end date
    entries.sort(key=lambda en: (0 if en.get("current") else 1, -_latest_month(en)))
    return {"id": "sec_experience", "type": "experience", "heading": HEADINGS["experience"], "entries": entries, "hidden": False}


def build_projects_section(projects: list[dict], *, weights: list[str], bullet_cap: int) -> dict:
    entries = [project_entry(pr, weights=weights, bullet_cap=bullet_cap) for pr in projects]
    return {"id": "sec_projects", "type": "projects", "heading": HEADINGS["projects"], "entries": entries, "hidden": False}


def build_education_section(profile: dict, *, exclude: set[str]) -> dict:
    p = ensure_profile_shape(profile)
    entries = [education_entry(e) for e in p.get("education", []) if f"education:{e['id']}" not in exclude]
    entries.sort(key=lambda en: (0 if en.get("current") else 1, -_latest_month(en)))
    return {"id": "sec_education", "type": "education", "heading": HEADINGS["education"], "entries": entries, "hidden": False}


def build_skills_section(profile: dict, *, requirements: list[dict] | None, exclude: set[str]) -> dict:
    items = _skills_list(profile, requirements, exclude)
    return {"id": "sec_skills", "type": "skills", "heading": HEADINGS["skills"], "items": items, "hidden": False}


def build_certifications_section(profile: dict, *, exclude: set[str]) -> dict:
    p = ensure_profile_shape(profile)
    entries = [certification_entry(c) for c in p.get("certifications", []) if f"certification:{c['id']}" not in exclude]
    return {"id": "sec_certifications", "type": "certifications", "heading": HEADINGS["certifications"], "entries": entries, "hidden": False}


def build_achievements_section(profile: dict, *, exclude: set[str]) -> dict:
    p = ensure_profile_shape(profile)
    entries = [achievement_entry(a) for a in p.get("achievements", []) if f"achievement:{a['id']}" not in exclude]
    return {"id": "sec_achievements", "type": "achievements", "heading": HEADINGS["achievements"], "entries": entries, "hidden": False}


def build_additional_section(profile: dict, *, exclude: set[str]) -> dict:
    entries = additional_entries(profile, exclude)
    return {"id": "sec_additional", "type": "additional", "heading": HEADINGS["additional"], "entries": entries, "hidden": False}


def section_order(early: bool) -> list[str]:
    if early:
        return ["sec_summary", "sec_education", "sec_projects", "sec_experience", "sec_skills", "sec_certifications", "sec_achievements", "sec_additional"]
    return ["sec_summary", "sec_experience", "sec_projects", "sec_skills", "sec_education", "sec_certifications", "sec_achievements", "sec_additional"]


def build_contact(profile: dict) -> dict:
    p = ensure_profile_shape(profile)
    personal = p.get("personal", {})
    vis = {**{k: True for k in ("email", "phone", "location", "linkedin", "github", "portfolio", "website")}, **(p.get("contact_visibility") or {})}
    contact = {
        "name": personal.get("name", ""),
        "email": personal.get("email", ""),
        "phone": personal.get("phone", ""),
        "location": personal.get("location", ""),
        "linkedin": personal.get("linkedin", ""),
        "github": personal.get("github", ""),
        "portfolio": personal.get("portfolio", ""),
        "website": personal.get("website", ""),
        "visible": vis,
        "links": [],
    }
    return contact


def _section_has_visible_content(section: dict) -> bool:
    t = section.get("type")
    if t == "summary":
        return bool(norm_ws(section.get("text", "")))
    if t == "skills":
        return bool(section.get("items"))
    return any(not e.get("hidden") for e in section.get("entries", []) or [])


def build_resume_content(
    profile: dict,
    *,
    template: str | None = None,
    kind: str = "general",
    requirements: list[dict] | None = None,
    evaluation: dict | None = None,
    selection: dict | None = None,
    has_job: bool = False,
) -> dict:
    """Build a complete resume content document strictly from profile facts."""
    p = ensure_profile_shape(profile)
    _, exclude = _norm_selection(selection)
    early = is_early_career(p)
    weights = _job_weights(requirements) if (kind == "tailored" and requirements) else []
    bullet_cap_exp = 5 if kind == "tailored" else (3 if early else 4)
    bullet_cap_prj = 3 if kind == "tailored" else 2

    matched_skill_names: list[str] = []
    if kind == "tailored":
        canon_to_name = {canonical_skill(s.get("name")): s.get("name", "") for s in p.get("skills", [])}
        for req in requirements or []:
            if req.get("excluded"):
                continue
            for canon in (req.get("all_of") or []) + (req.get("any_of") or []):
                if canon in canon_to_name:
                    matched_skill_names.append(skill_display_name(canon) if canonical_skill(canon_to_name[canon]) == canon else canon_to_name[canon])

    projects, omitted = select_projects(
        p, early=early, kind=kind, weights=weights, requirements=requirements, evaluation=evaluation, selection=selection, has_job=has_job
    )

    sections_by_id: dict[str, dict] = {
        "sec_summary": build_summary_section(p, requirements=requirements, matched_skill_names=matched_skill_names, kind=kind),
        "sec_experience": build_experience_section(p, exclude=exclude, weights=weights, bullet_cap=bullet_cap_exp),
        "sec_projects": build_projects_section(projects, weights=weights, bullet_cap=bullet_cap_prj),
        "sec_education": build_education_section(p, exclude=exclude),
        "sec_skills": build_skills_section(p, requirements=requirements if kind == "tailored" else None, exclude=exclude),
        "sec_certifications": build_certifications_section(p, exclude=exclude),
        "sec_achievements": build_achievements_section(p, exclude=exclude),
        "sec_additional": build_additional_section(p, exclude=exclude),
    }
    order = section_order(early)
    sections = [sections_by_id[sid] for sid in order if sid in sections_by_id and _section_has_visible_content(sections_by_id[sid])]
    content = {
        "version": 1,
        "template": resolve_template(template or DEFAULT_TEMPLATE),
        "contact": build_contact(p),
        "sections": sections,
        "format_options": {},
    }
    content["_meta"] = {
        "early_career": early,
        "section_order": [s["id"] for s in sections],
        "projects_included": [pr["id"] for pr in projects],
        "projects_omitted": omitted,
        "matched_skills": list(dict.fromkeys(matched_skill_names)),
    }
    return content


def public_content(content: dict) -> dict:
    """Content without internal build metadata."""
    out = dict(content or {})
    out.pop("_meta", None)
    return out


def regenerate_section_in_content(content: dict, section_id: str, profile: dict, *, kind: str = "general", requirements: list[dict] | None = None, evaluation: dict | None = None, selection: dict | None = None, has_job: bool = False) -> dict:
    """Rebuild a single section from the profile, leaving other sections untouched."""
    import copy

    p = ensure_profile_shape(profile)
    _, exclude = _norm_selection(selection)
    weights = _job_weights(requirements) if (kind == "tailored" and requirements) else []
    early = is_early_career(p)
    new_content = copy.deepcopy(content)
    sections: list[dict] = new_content.setdefault("sections", [])
    canonical = {s.get("id"): s for s in sections}
    built: dict | None = None
    if section_id == "sec_summary":
        matched = []
        for req in requirements or []:
            for canon in (req.get("all_of") or []) + (req.get("any_of") or []):
                if any(canonical_skill(s.get("name")) == canon for s in p.get("skills", [])):
                    matched.append(skill_display_name(canon))
        built = build_summary_section(p, requirements=requirements, matched_skill_names=matched, kind=kind)
    elif section_id == "sec_experience":
        built = build_experience_section(p, exclude=exclude, weights=weights, bullet_cap=5 if kind == "tailored" else (3 if early else 4))
    elif section_id == "sec_projects":
        projects, _ = select_projects(p, early=early, kind=kind, weights=weights, requirements=requirements, evaluation=evaluation, selection=selection, has_job=has_job)
        built = build_projects_section(projects, weights=weights, bullet_cap=3 if kind == "tailored" else 2)
    elif section_id == "sec_education":
        built = build_education_section(p, exclude=exclude)
    elif section_id == "sec_skills":
        built = build_skills_section(p, requirements=requirements if kind == "tailored" else None, exclude=exclude)
    elif section_id == "sec_certifications":
        built = build_certifications_section(p, exclude=exclude)
    elif section_id == "sec_achievements":
        built = build_achievements_section(p, exclude=exclude)
    elif section_id == "sec_additional":
        built = build_additional_section(p, exclude=exclude)
    if built is None or not _section_has_visible_content(built):
        # If regenerating a section that now has no content, keep an empty section out of the document
        new_content["sections"] = [s for s in sections if s.get("id") != section_id]
        return new_content
    replaced = False
    for i, s in enumerate(sections):
        if s.get("id") == section_id:
            old = s
            built["hidden"] = bool(old.get("hidden", False))
            sections[i] = built
            replaced = True
            break
    if not replaced:
        order = section_order(early)
        position = order.index(section_id) if section_id in order else len(order)
        insert_at = 0
        for i, s in enumerate(sections):
            sid = s.get("id", "")
            if sid in order and order.index(sid) < position:
                insert_at = i + 1
        sections.insert(insert_at, built)
    return new_content


def refresh_contact_in_content(content: dict, profile: dict) -> dict:
    """Keep generated resume contact details aligned with profile contact visibility (used on regenerate)."""
    out = dict(content or {})
    fresh = build_contact(profile)
    old = out.get("contact") or {}
    # Preserve explicit per-resume contact visibility toggles if set
    if old.get("visible"):
        fresh["visible"] = {**fresh["visible"], **old["visible"]}
    out["contact"] = fresh
    return out


def usable_profile(profile: dict) -> bool:
    return profile_has_usable_content(profile)


def resume_display_name(kind: str, profile: dict, job: dict | None = None) -> str:
    p = ensure_profile_shape(profile)
    role = ""
    if job and (job.get("title") or job.get("title_guess")):
        role = job.get("title") or job.get("title_guess") or ""
    if not role and p.get("experience"):
        role = p["experience"][0].get("title", "")
    if kind == "tailored" and job:
        company = job.get("employer") or job.get("company") or ""
        if role and company:
            return f"{role} — {company}"
        if role:
            return f"Tailored resume — {role}"
        return "Tailored resume"
    if role:
        return f"General resume — {role}"
    return "General resume"


def count_words(text: str) -> int:
    return len(tokens(text))


def content_word_count(content: dict) -> int:
    from .content import content_text

    return len(tokens(content_text(content)))


def section_brief(content: dict) -> list[dict]:
    out = []
    for s in iter_sections(content):
        out.append({
            "id": s.get("id"),
            "type": s.get("type"),
            "heading": s.get("heading"),
            "has_content": _section_has_visible_content(s),
            "hidden": bool(s.get("hidden", False)),
        })
    return out
