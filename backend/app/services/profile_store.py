from __future__ import annotations

import copy
from typing import Any

from ..models import new_id, utcnow
from .textutil import (
    canonical_skill,
    content_words,
    dedupe_strings,
    find_skills_in_text,
    format_date_range,
    iso,
    norm_key,
    norm_ws,
    parse_single_date,
    skill_display_name,
    word_in,
)

PERSONAL_FIELDS = ["name", "email", "phone", "location", "linkedin", "github", "portfolio", "website", "headline", "summary"]
CONTACT_VISIBILITY_FIELDS = ["email", "phone", "location", "linkedin", "github", "portfolio", "website"]
EXPERIENCE_SCALARS = ["company", "title", "employment_type", "location", "start_date", "end_date"]
EXPERIENCE_ARRAYS = ["responsibilities", "contributions", "achievements", "business_impact", "tools"]
PROJECT_SCALARS = ["name", "start_date", "end_date", "description", "problem", "contribution", "challenges", "solution", "results", "link", "organization", "experience_id"]
EDUCATION_SCALARS = ["institution", "degree", "field", "start_date", "end_date", "grade", "location"]
EDUCATION_ARRAYS = ["achievements"]
SKILL_SCALARS = ["name", "proficiency", "years_experience"]
CERT_SCALARS = ["name", "issuer", "issue_date", "expiration_date", "credential_url"]
ACHIEVEMENT_SCALARS = ["name", "description", "issuer", "date", "action", "result", "scale", "time_period", "measurement"]
ADDITIONAL_LISTS = ["publications", "patents", "languages", "volunteering", "extracurricular", "competitive_programming", "other"]


def empty_additional() -> dict:
    return {k: [] for k in ADDITIONAL_LISTS}


def default_contact_visibility() -> dict:
    return {k: True for k in CONTACT_VISIBILITY_FIELDS}


def empty_profile() -> dict:
    return {
        "personal": {k: "" for k in PERSONAL_FIELDS},
        "experience": [],
        "projects": [],
        "education": [],
        "skills": [],
        "certifications": [],
        "achievements": [],
        "additional": empty_additional(),
        "facts": {},
        "confirmed_words": [],
        "skipped_questions": [],
        "contact_visibility": default_contact_visibility(),
    }


def new_experience(**kw) -> dict:
    base = {
        "id": new_id("exp_"), "company": "", "title": "", "employment_type": "", "location": "",
        "start_date": "", "end_date": "", "current": False,
        "responsibilities": [], "contributions": [], "achievements": [], "business_impact": [], "tools": [],
    }
    base.update({k: v for k, v in kw.items() if v is not None})
    return base


def new_project(**kw) -> dict:
    base = {
        "id": new_id("prj_"), "name": "", "start_date": "", "end_date": "", "current": False,
        "description": "", "problem": "", "contribution": "", "challenges": "", "solution": "",
        "results": "", "tools": [], "link": "", "organization": "", "experience_id": None,
    }
    base.update({k: v for k, v in kw.items() if v is not None})
    return base


def new_education(**kw) -> dict:
    base = {
        "id": new_id("edu_"), "institution": "", "degree": "", "field": "", "start_date": "", "end_date": "",
        "current": False, "expected": False, "grade": "", "location": "", "achievements": [],
    }
    base.update({k: v for k, v in kw.items() if v is not None})
    return base


def new_skill(**kw) -> dict:
    base = {"id": new_id("skl_"), "name": "", "proficiency": "", "years_experience": None, "links": []}
    base.update({k: v for k, v in kw.items() if v is not None})
    canon = canonical_skill(base.get("name"))
    base["name"] = skill_display_name(canon) if canon else norm_ws(base.get("name"))
    return base


def new_certification(**kw) -> dict:
    base = {"id": new_id("crt_"), "name": "", "issuer": "", "issue_date": "", "expiration_date": "", "credential_url": ""}
    base.update({k: v for k, v in kw.items() if v is not None})
    return base


def new_achievement(**kw) -> dict:
    base = {
        "id": new_id("ach_"), "name": "", "description": "", "issuer": "", "date": "",
        "action": "", "result": "", "scale": "", "time_period": "", "measurement": "",
    }
    base.update({k: v for k, v in kw.items() if v is not None})
    return base


def new_additional_item(**kw) -> dict:
    base = {"id": new_id("add_"), "name": "", "description": "", "date": "", "issuer": "", "url": "", "proficiency": ""}
    base.update({k: v for k, v in kw.items() if v is not None})
    return base


def normalize_date_input(value: Any) -> str:
    """Normalize user-entered dates to YYYY-MM or YYYY (keeps unparseable values as typed)."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(int(value))
    s = norm_ws(str(value))
    if not s:
        return ""
    if s.lower() in {"present", "current", "now", "ongoing"}:
        return ""
    parsed = parse_single_date(s)
    if parsed:
        y, m = parsed
        return f"{y:04d}-{m:02d}" if m else f"{y:04d}"
    return s


def normalize_entry_dates(entry: dict) -> None:
    for k in ("start_date", "end_date", "issue_date", "expiration_date", "date"):
        if k in entry and isinstance(entry[k], str):
            entry[k] = normalize_date_input(entry[k])


def ensure_profile_shape(data: dict | None, copy_data: bool = True) -> dict:
    """Make sure a stored/loaded profile has every section without dropping unknown content.

    By default a deep copy is returned. Internal mutators pass copy_data=False so their
    changes apply to the object they were given."""
    base = empty_profile()
    if not isinstance(data, dict):
        return base
    out = copy.deepcopy(data) if copy_data else data
    for k, v in base.items():
        if k not in out or out[k] is None:
            out[k] = copy.deepcopy(v)
    for k, v in base["personal"].items():
        out["personal"].setdefault(k, v)
    for k in ADDITIONAL_LISTS:
        out["additional"].setdefault(k, [])
    for k in CONTACT_VISIBILITY_FIELDS:
        out["contact_visibility"].setdefault(k, True)
    for k in ("facts",):
        if not isinstance(out.get(k), dict):
            out[k] = {}
    for k in ("confirmed_words", "skipped_questions"):
        if not isinstance(out.get(k), list):
            out[k] = []
    # Backfill ids so that provenance paths and edits are stable.
    prefixes = {
        "experience": "exp_", "projects": "prj_", "education": "edu_", "skills": "skl_",
        "certifications": "crt_", "achievements": "ach_",
    }
    for section, prefix in prefixes.items():
        for entry in out.get(section, []) or []:
            if isinstance(entry, dict) and not entry.get("id"):
                entry["id"] = new_id(prefix)
    for lst in ADDITIONAL_LISTS:
        for entry in out["additional"].get(lst, []) or []:
            if isinstance(entry, dict) and not entry.get("id"):
                entry["id"] = new_id("add_")
    for s in out.get("skills", []) or []:
        if isinstance(s, dict):
            if not isinstance(s.get("links"), list):
                s["links"] = []
            if s.get("years_experience") in ("", "0", 0):
                s["years_experience"] = None if s.get("years_experience") in ("", None) else s.get("years_experience")
    return out


def profile_has_usable_content(data: dict) -> bool:
    d = ensure_profile_shape(data)
    if any(d.get(k) for k in ("experience", "projects", "education", "certifications", "achievements")):
        return True
    if any(d["additional"].get(k) for k in ADDITIONAL_LISTS):
        return True
    return False


def starter_example() -> dict:
    return {
        "title": "Need a starting point? Here is one real detail from a typical project",
        "example": "Built a personal expense tracker as a class project: a Python script that reads receipts from CSV files and summarizes monthly spending by category.",
        "prompt": "Tell us one real thing you did — a project, a job, a course or a volunteering role. Even one sentence is enough.",
        "fields": [
            {"key": "title", "label": "What was it? (project, role, course or activity)", "placeholder": "e.g. Personal expense tracker"},
            {"key": "what_you_did", "label": "What did you do?", "placeholder": "e.g. Built a Python script that summarizes monthly spending by category"},
        ],
    }


def profile_stats(data: dict) -> dict:
    d = ensure_profile_shape(data)
    return {
        "experience": len(d["experience"]),
        "projects": len(d["projects"]),
        "education": len(d["education"]),
        "skills": len(d["skills"]),
        "certifications": len(d["certifications"]),
        "achievements": len(d["achievements"]),
        "additional": sum(len(d["additional"].get(k, [])) for k in ADDITIONAL_LISTS),
        "has_usable_content": profile_has_usable_content(d),
    }


def entry_text(entry: dict) -> str:
    """Flatten an entry into searchable text."""
    parts: list[str] = []
    for v in entry.values():
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    parts.append(" ".join(str(x) for x in item.values() if isinstance(x, str)))
    return " \n".join(p for p in parts if p)


def experience_text(e: dict) -> str:
    arrays = []
    for k in EXPERIENCE_ARRAYS:
        arrays.extend(e.get(k) or [])
    return " ".join(str(x) for x in [e.get("title", ""), e.get("company", ""), e.get("employment_type", ""), e.get("location", ""), *arrays])


def project_text(p: dict) -> str:
    return " ".join(str(x) for x in [p.get("name", ""), p.get("description", ""), p.get("problem", ""), p.get("contribution", ""), p.get("challenges", ""), p.get("solution", ""), p.get("results", ""), p.get("organization", ""), *(p.get("tools") or [])])


def experience_display(e: dict) -> str:
    title = e.get("title") or "Role"
    company = e.get("company") or ""
    return f"{title} at {company}" if company else title


def project_display(p: dict) -> str:
    return p.get("name") or "Project"


def refresh_skill_links(data: dict) -> None:
    """Link skills to the jobs/projects where they are used, without dropping manual links."""
    d = ensure_profile_shape(data, copy_data=False)
    for skill in d["skills"]:
        canon = canonical_skill(skill.get("name"))
        aliases = [skill.get("name", "")] + ([canon] if canon else [])
        from .textutil import aliases_for

        aliases = list(dict.fromkeys([a for a in aliases if a] + aliases_for(canon)))
        links = list(skill.get("links") or [])
        existing = {(l.get("type"), l.get("id")) for l in links if isinstance(l, dict)}
        for e in d["experience"]:
            text = experience_text(e)
            if any(word_in(text, a) for a in aliases if len(a) > 1):
                key = ("experience", e["id"])
                if key not in existing:
                    links.append({"type": "experience", "id": e["id"]})
                    existing.add(key)
        for p in d["projects"]:
            text = project_text(p)
            if any(word_in(text, a) for a in aliases if len(a) > 1):
                key = ("project", p["id"])
                if key not in existing:
                    links.append({"type": "project", "id": p["id"]})
                    existing.add(key)
        skill["links"] = links


def prune_skill_links(data: dict) -> None:
    d = ensure_profile_shape(data, copy_data=False)
    exp_ids = {e["id"] for e in d["experience"]}
    prj_ids = {p["id"] for p in d["projects"]}
    for skill in d["skills"]:
        skill["links"] = [
            l for l in (skill.get("links") or [])
            if isinstance(l, dict) and ((l.get("type") == "experience" and l.get("id") in exp_ids) or (l.get("type") == "project" and l.get("id") in prj_ids))
        ]


def manual_ref(floor: int, kind: str = "manual", **extra) -> dict:
    ref = {"kind": kind, "manual": True, "floor": floor, "at": iso(utcnow())}
    ref.update(extra)
    return ref


def apply_manual_profile_edit(old: dict, new: dict, floor: int) -> dict:
    """Apply a user's manual profile edits. Changed/new fields become manual-sourced with a floor
    equal to the user's current upload sequence, so older in-flight imports cannot overwrite them."""
    old = ensure_profile_shape(old)
    new = ensure_profile_shape(new)
    out = copy.deepcopy(new)
    facts: dict = copy.deepcopy(old.get("facts", {}))
    ref = manual_ref(floor)

    def mark(path: str) -> None:
        facts[path] = [dict(ref)]

    def clear_paths(prefix: str) -> None:
        for p in list(facts.keys()):
            if p == prefix or p.startswith(prefix + "."):
                facts.pop(p, None)

    # Personal
    for k in PERSONAL_FIELDS:
        p = f"personal.{k}"
        if norm_ws(str(new["personal"].get(k, ""))) != norm_ws(str(old["personal"].get(k, ""))):
            mark(p)
        elif old["personal"].get(k) and not new["personal"].get(k) and p not in facts:
            mark(p)
    for k in CONTACT_VISIBILITY_FIELDS + []:
        pass
    out["contact_visibility"] = {**default_contact_visibility(), **(new.get("contact_visibility") or {})}

    section_specs = {
        "experience": ("experience", "exp_", EXPERIENCE_SCALARS + EXPERIENCE_ARRAYS + ["current"]),
        "projects": ("project", "prj_", PROJECT_SCALARS + ["current"]),
        "education": ("education", "edu_", EDUCATION_SCALARS + EDUCATION_ARRAYS + ["current", "expected"]),
        "skills": ("skill", "skl_", SKILL_SCALARS + ["links"]),
        "certifications": ("certification", "crt_", CERT_SCALARS),
        "achievements": ("achievement", "ach_", ACHIEVEMENT_SCALARS),
    }
    for section, (prefix, idpref, fields) in section_specs.items():
        old_entries = {e["id"]: e for e in old.get(section, [])}
        new_entries = out.get(section, [])
        seen: set[str] = set()
        for entry in new_entries:
            eid = entry.get("id") or new_id(idpref)
            entry["id"] = eid
            seen.add(eid)
            normalize_entry_dates(entry)
            old_entry = old_entries.get(eid)
            if old_entry is None:
                for f in fields:
                    if f in entry:
                        if isinstance(entry[f], list):
                            if entry[f]:
                                mark(f"{prefix}.{eid}.{f}")
                        elif entry[f] not in ("", None, False):
                            mark(f"{prefix}.{eid}.{f}")
                continue
            for f in fields:
                ov, nv = old_entry.get(f), entry.get(f)
                if isinstance(nv, list) and isinstance(ov, list):
                    if nv != ov:
                        mark(f"{prefix}.{eid}.{f}")
                elif nv != ov:
                    mark(f"{prefix}.{eid}.{f}")
        for eid in old_entries:
            if eid not in seen:
                clear_paths(f"{prefix}.{eid}")

    # Additional lists
    old_add = old.get("additional", {})
    for lst in ADDITIONAL_LISTS:
        old_items = {i["id"]: i for i in old_add.get(lst, [])}
        new_items = out["additional"].get(lst, [])
        seen = set()
        for item in new_items:
            iid = item.get("id") or new_id("add_")
            item["id"] = iid
            seen.add(iid)
            normalize_entry_dates(item)
            old_item = old_items.get(iid)
            if old_item is None:
                for f, v in item.items():
                    if f != "id" and v not in ("", None, [], False):
                        mark(f"additional.{lst}.{iid}.{f}")
            else:
                for f, v in item.items():
                    if f != "id" and v != old_item.get(f):
                        mark(f"additional.{lst}.{iid}.{f}")
        for iid in old_items:
            if iid not in seen:
                clear_paths(f"additional.{lst}.{iid}")

    # Remove provenance for paths whose values no longer exist
    valid_paths = collect_valid_paths(out)
    facts = {p: refs for p, refs in facts.items() if p in valid_paths}

    out["facts"] = facts
    for k in ("confirmed_words", "skipped_questions"):
        if not isinstance(out.get(k), list):
            out[k] = old.get(k, [])
    prune_skill_links(out)
    refresh_skill_links(out)
    # Normalize dedupe of arrays
    for e in out["experience"]:
        for k in EXPERIENCE_ARRAYS:
            e[k] = dedupe_strings(list(e.get(k) or []))
    for e in out["projects"]:
        e["tools"] = dedupe_strings(list(e.get("tools") or []))
    for e in out["education"]:
        e["achievements"] = dedupe_strings(list(e.get("achievements") or []))
    # Skills keep unique canonicals
    seen_skills: dict[str, dict] = {}
    unique_skills = []
    for s in out["skills"]:
        canon = canonical_skill(s.get("name")) or norm_key(s.get("name"))
        if not canon:
            continue
        if canon in seen_skills:
            existing = seen_skills[canon]
            for l in s.get("links") or []:
                if l not in existing["links"]:
                    existing["links"].append(l)
            if s.get("proficiency") and not existing.get("proficiency"):
                existing["proficiency"] = s["proficiency"]
            if s.get("years_experience") is not None and existing.get("years_experience") is None:
                existing["years_experience"] = s["years_experience"]
            continue
        seen_skills[canon] = s
        unique_skills.append(s)
    out["skills"] = unique_skills
    return out


def collect_valid_paths(data: dict) -> set[str]:
    d = ensure_profile_shape(data)
    paths: set[str] = set()
    for k in PERSONAL_FIELDS:
        paths.add(f"personal.{k}")
    for e in d["experience"]:
        for f in EXPERIENCE_SCALARS + EXPERIENCE_ARRAYS + ["current"]:
            paths.add(f"experience.{e['id']}.{f}")
    for e in d["projects"]:
        for f in PROJECT_SCALARS + ["current"]:
            paths.add(f"project.{e['id']}.{f}")
    for e in d["education"]:
        for f in EDUCATION_SCALARS + EDUCATION_ARRAYS + ["current", "expected"]:
            paths.add(f"education.{e['id']}.{f}")
    for e in d["skills"]:
        for f in SKILL_SCALARS + ["links"]:
            paths.add(f"skill.{e['id']}.{f}")
    for e in d["certifications"]:
        for f in CERT_SCALARS:
            paths.add(f"certification.{e['id']}.{f}")
    for e in d["achievements"]:
        for f in ACHIEVEMENT_SCALARS:
            paths.add(f"achievement.{e['id']}.{f}")
    for lst in ADDITIONAL_LISTS:
        for e in d["additional"].get(lst, []):
            for f in ("name", "description", "date", "issuer", "url", "proficiency"):
                paths.add(f"additional.{lst}.{e['id']}.{f}")
    return paths


def remove_upload_provenance(data: dict, upload_id: int) -> int:
    """Remove source references (and therefore source previews) pointing at a deleted upload.
    The facts themselves stay in the profile."""
    d = ensure_profile_shape(data, copy_data=False)
    removed = 0
    for path in list(d["facts"].keys()):
        refs = [r for r in d["facts"][path] if r.get("upload_id") != upload_id]
        removed += len(d["facts"][path]) - len(refs)
        if refs:
            d["facts"][path] = refs
        else:
            d["facts"].pop(path, None)
    return removed


def fact_label(path: str, data: dict) -> str:
    """Human readable label for a provenance path."""
    d = ensure_profile_shape(data)
    parts = path.split(".")
    prefix = parts[0]
    readable = lambda s: s.replace("_", " ").capitalize()
    try:
        if prefix == "personal":
            return f"Personal info — {readable(parts[1])}"
        if prefix == "experience":
            e = next((x for x in d["experience"] if x["id"] == parts[1]), None)
            name = experience_display(e) if e else "Experience"
            return f"{name} — {readable(parts[2])}"
        if prefix == "project":
            e = next((x for x in d["projects"] if x["id"] == parts[1]), None)
            return f"{project_display(e) if e else 'Project'} — {readable(parts[2])}"
        if prefix == "education":
            e = next((x for x in d["education"] if x["id"] == parts[1]), None)
            label = f"{e.get('degree','')} {e.get('institution','')}".strip() if e else "Education"
            return f"{label} — {readable(parts[2])}"
        if prefix == "skill":
            e = next((x for x in d["skills"] if x["id"] == parts[1]), None)
            return f"Skill — {e.get('name') if e else parts[1]}"
        if prefix == "certification":
            e = next((x for x in d["certifications"] if x["id"] == parts[1]), None)
            return f"Certification — {e.get('name') if e else parts[1]}"
        if prefix == "achievement":
            e = next((x for x in d["achievements"] if x["id"] == parts[1]), None)
            return f"Achievement — {(e.get('name') or e.get('description',''))[:50] if e else parts[1]}"
        if prefix == "additional":
            item = None
            for x in d["additional"].get(parts[1], []):
                if x["id"] == parts[2]:
                    item = x
                    break
            return f"{readable(parts[1])} — {(item.get('name') if item else '')}"
    except Exception:
        pass
    return readable(path.replace(".", " / "))


def resolve_fact(profile_data: dict, path: str) -> dict:
    """Return the current value and source refs for a provenance path."""
    d = ensure_profile_shape(profile_data)
    parts = path.split(".")
    value: Any = None
    try:
        if parts[0] == "personal" and len(parts) >= 2:
            value = d["personal"].get(parts[1])
        elif parts[0] == "experience":
            entry = next(x for x in d["experience"] if x["id"] == parts[1])
            value = entry.get(parts[2])
        elif parts[0] == "project":
            entry = next(x for x in d["projects"] if x["id"] == parts[1])
            value = entry.get(parts[2])
        elif parts[0] == "education":
            entry = next(x for x in d["education"] if x["id"] == parts[1])
            value = entry.get(parts[2])
        elif parts[0] == "skill":
            entry = next(x for x in d["skills"] if x["id"] == parts[1])
            value = entry.get(parts[2])
        elif parts[0] == "certification":
            entry = next(x for x in d["certifications"] if x["id"] == parts[1])
            value = entry.get(parts[2])
        elif parts[0] == "achievement":
            entry = next(x for x in d["achievements"] if x["id"] == parts[1])
            value = entry.get(parts[2])
        elif parts[0] == "additional" and len(parts) >= 4:
            entry = next(x for x in d["additional"].get(parts[1], []) if x["id"] == parts[2])
            value = entry.get(parts[3])
    except (StopIteration, KeyError, IndexError):
        value = None
    return {
        "path": path,
        "label": fact_label(path, d),
        "value": value,
        "sources": d["facts"].get(path, []),
    }


def format_profile_date_range(start: str, end: str, current: bool = False) -> str:
    s = parse_single_date(start) if start else None
    e = parse_single_date(end) if end else None
    if current:
        return format_date_range(s, None, True)
    return format_date_range(s, e, False)


def describe_value(v: Any) -> str:
    if isinstance(v, list):
        return "; ".join(str(x) for x in v)
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return "" if v is None else str(v)


def derived_short_summary(data: dict) -> str:
    """Build a factual one-line summary from profile fields (never invents claims)."""
    d = ensure_profile_shape(data)
    parts = []
    if d["personal"].get("headline"):
        parts.append(d["personal"]["headline"].strip())
    elif d["experience"]:
        e = d["experience"][0]
        parts.append(experience_display(e))
    if d["experience"]:
        skills = [s["name"] for s in d["skills"][:5]]
        if skills:
            parts.append("Skills: " + ", ".join(skills))
    return ". ".join(p.rstrip(".") for p in parts if p) + ("." if parts else "")
