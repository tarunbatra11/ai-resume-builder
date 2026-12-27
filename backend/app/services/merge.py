from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from ..models import new_id, utcnow
from .profile_store import (
    ADDITIONAL_LISTS,
    ACHIEVEMENT_SCALARS,
    CERT_SCALARS,
    EDUCATION_ARRAYS,
    EDUCATION_SCALARS,
    EXPERIENCE_ARRAYS,
    EXPERIENCE_SCALARS,
    PERSONAL_FIELDS,
    PROJECT_SCALARS,
    SKILL_SCALARS,
    ensure_profile_shape,
    new_achievement,
    new_additional_item,
    new_certification,
    new_education,
    new_experience,
    new_project,
    new_skill,
    normalize_date_input,
    prune_skill_links,
    refresh_skill_links,
)
from .profile_store import describe_value
from .textutil import (
    canonical_skill,
    dedupe_strings,
    is_duplicate_text,
    iso,
    norm_key,
    norm_ws,
    parse_single_date,
    similarity,
    skill_display_name,
)


def _blank(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return not v.strip()
    if isinstance(v, (list, dict)):
        return len(v) == 0
    return False


def _upload_ref(ctx: dict, passage: str | None = None, kind: str = "upload") -> dict:
    return {
        "kind": kind,
        "upload_id": ctx.get("upload_id"),
        "filename": ctx.get("filename"),
        "upload_order": ctx.get("upload_order"),
        "passage": passage or ctx.get("passage") or "",
        "imported_at": iso(utcnow()),
    }


def _latest_ref(refs: list[dict]) -> dict | None:
    if not refs:
        return None

    def key(r: dict):
        if r.get("manual"):
            return (1, r.get("floor", 0), r.get("at") or "")
        return (0, r.get("upload_order", 0), r.get("imported_at") or "")

    return max(refs, key=key)


def can_override(refs: list[dict], order: int) -> bool:
    if not refs:
        return True
    latest = _latest_ref(refs)
    if latest is None:
        return True
    if latest.get("manual"):
        return order > int(latest.get("floor", 0))
    return order >= int(latest.get("upload_order", 0))


def _values_equal(a: Any, b: Any) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return norm_ws(a).lower() == norm_ws(b).lower()
    return a == b


@dataclass
class MergeReport:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    sections: dict = field(default_factory=dict)
    conflicts: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    new_entries: list = field(default_factory=list)
    updated_entries: list = field(default_factory=list)
    unchanged_entries: list = field(default_factory=list)

    def bump(self, section: str, kind: str, n: int = 1) -> None:
        sec = self.sections.setdefault(section, {"added": 0, "updated": 0, "unchanged": 0})
        sec[kind] += n
        setattr(self, kind, getattr(self, kind) + n)

    def as_dict(self) -> dict:
        return {
            "added": self.added,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "sections": self.sections,
            "conflicts": self.conflicts,
            "notes": self.notes,
            "new_entries": self.new_entries,
            "updated_entries": self.updated_entries,
        }


def merge_scalar(target: dict, fieldname: str, value: Any, path: str, facts: dict, ctx: dict, report: MergeReport, section: str, label: str, passage: str | None = None) -> str:
    if _blank(value):
        return "blank"
    if isinstance(value, str):
        value = value.strip()
    order = int(ctx["upload_order"])
    current = target.get(fieldname)
    refs = facts.get(path, [])
    ref = _upload_ref(ctx, passage)
    if _blank(current):
        if refs and not can_override(refs, order):
            report.bump(section, "unchanged")
            return "blocked"
        target[fieldname] = value
        facts[path] = [ref]
        report.bump(section, "added")
        return "added"
    if _values_equal(current, value):
        if not refs:
            facts[path] = [ref]
        report.bump(section, "unchanged")
        return "unchanged"
    if not can_override(refs, order):
        report.bump(section, "unchanged")
        report.notes.append(f"Kept existing {label} (from a newer manual correction or upload) over {ctx.get('filename')}.")
        return "blocked"
    old = current
    target[fieldname] = value
    facts[path] = [ref]
    report.bump(section, "updated")
    report.conflicts.append({
        "path": path,
        "label": label,
        "old": describe_value(old),
        "new": describe_value(value),
        "winner_file": ctx.get("filename"),
        "winner_upload_id": ctx.get("upload_id"),
        "winner_order": order,
        "loser_file": (latest.get("filename") if (latest := _latest_ref(refs)) and not latest.get("manual") else None),
        "reason": "Latest uploaded resume wins automatically; blank values never erase facts.",
    })
    return "updated"


def merge_array(target: dict, fieldname: str, values: list, path: str, facts: dict, ctx: dict, report: MergeReport, section: str, label: str, passage: str | None = None) -> None:
    clean = []
    for v in values or []:
        if isinstance(v, str) and v.strip():
            clean.append(norm_ws(v))
    if not clean:
        return
    existing = target.setdefault(fieldname, [])
    changed = False
    for v in clean:
        if any(is_duplicate_text(v, e, 0.86) or norm_key(v) == norm_key(e) for e in existing):
            report.bump(section, "unchanged")
        else:
            existing.append(v)
            report.bump(section, "added")
            changed = True
    refs = list(facts.get(path, []))
    ref = _upload_ref(ctx, passage)
    # keep one ref per upload for this field
    refs = [r for r in refs if not (r.get("kind") == "upload" and r.get("upload_id") == ref.get("upload_id"))]
    refs.append(ref)
    facts[path] = refs
    if changed and section not in ("_",):
        pass


def _intervals_overlap(a_start, a_end, a_current, b_start, b_end, b_current) -> bool:
    from datetime import date

    def to_idx(ym, *, end: bool):
        if not ym:
            return None
        y, m = ym
        if m is None:
            m = 12 if end else 1
        return y * 12 + (m - 1)

    today = date.today()
    sa, sb = to_idx(a_start, end=False), to_idx(b_start, end=False)
    if sa is not None and sb is not None and sa == sb:
        return True
    ea = today.year * 12 + today.month - 1 if a_current else to_idx(a_end, end=True)
    eb = today.year * 12 + today.month - 1 if b_current else to_idx(b_end, end=True)
    lo_a, lo_b = sa, sb
    hi_a, hi_b = ea, eb
    if lo_a is None or lo_b is None:
        return True
    if hi_a is None:
        hi_a = 10**9
    if hi_b is None:
        hi_b = 10**9
    if hi_a < lo_a:
        hi_a = lo_a
    if hi_b < lo_b:
        hi_b = lo_b
    return max(lo_a, lo_b) <= min(hi_a, hi_b)


def _titles_match(a: str, b: str) -> bool:
    na, nb = norm_key(a), norm_key(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    return similarity(a, b) >= 0.9


def _companies_match(a: str, b: str) -> bool:
    na, nb = norm_key(a), norm_key(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if min(len(na), len(nb)) >= 4 and (na in nb or nb in na):
        return True
    return similarity(a, b) >= 0.88 and abs(len(na) - len(nb)) <= 6


DEGREE_LEVELS = [
    ("phd", ["phd", "ph.d", "doctorate", "doctoral", "d.phil"]),
    ("master", ["master", "masters", "m.tech", "mtech", "m.e", "m.e.", "m.s", "ms", "m.sc", "msc", "mba", "mca", "m.com", "post graduate", "postgraduate", "pgdm"]),
    ("bachelor", ["bachelor", "bachelors", "b.tech", "btech", "b.e", "be", "b.s", "bs", "b.sc", "bsc", "bca", "b.com", "bcom", "bba", "undergraduate", "b.a", "ba"]),
    ("diploma", ["diploma", "polytechnic", "advanced diploma"]),
    ("high_school", ["high school", "higher secondary", "senior secondary", "secondary", "12th", "10th", "hsc", "ssc", "cbse", "icse", "intermediate"]),
]


def degree_level(degree: str | None) -> str:
    d = norm_ws(degree or "").lower()
    if not d:
        return ""
    for level, keys in DEGREE_LEVELS:
        for k in keys:
            if len(k) <= 3 and k.replace(".", "").isalpha():
                # short forms must match as a token
                import re

                if re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", d):
                    return level
            elif k in d:
                return level
    return ""


def _match_experience(entries: list[dict], cand: dict) -> tuple[dict | None, str]:
    c_start = parse_single_date(cand.get("start_date", ""))
    c_end = parse_single_date(cand.get("end_date", ""))
    c_cur = bool(cand.get("current"))
    c_company, c_title = cand.get("company", ""), cand.get("title", "")
    candidates: list[dict] = []
    for e in entries:
        e_start = parse_single_date(e.get("start_date", ""))
        e_end = parse_single_date(e.get("end_date", ""))
        e_cur = bool(e.get("current"))
        if c_company and e.get("company"):
            if not _companies_match(c_company, e["company"]):
                continue
        if c_title and e.get("title"):
            if not _titles_match(c_title, e["title"]):
                continue
        if not (c_company or c_title):
            continue
        # If the candidate has only a title and the existing entry has a company, only match when title is unique
        if not c_company and not e.get("company") and not c_title:
            continue
        if c_start and e_start and c_start != e_start:
            if not _intervals_overlap(e_start, e_end, e_cur, c_start, c_end, c_cur):
                continue
        candidates.append(e)
    if not candidates:
        return None, ""
    if len(candidates) == 1:
        return candidates[0], "matched"
    # Prefer exact start date match, then role with missing dates
    for e in candidates:
        if c_start and parse_single_date(e.get("start_date", "")) == c_start:
            return e, "matched"
    for e in candidates:
        if not e.get("start_date"):
            return e, "matched"
    return candidates[0], "matched"


def _match_project(entries: list[dict], cand: dict) -> dict | None:
    name = cand.get("name", "")
    if not name:
        return None
    for e in entries:
        if _companies_match(name, e.get("name", "")) or norm_key(name) == norm_key(e.get("name", "")):
            return e
    for e in entries:
        if similarity(name, e.get("name", "")) >= 0.9 and norm_key(name) and norm_key(e.get("name", "")):
            return e
    return None


def _match_education(entries: list[dict], cand: dict) -> dict | None:
    inst = cand.get("institution", "")
    if not inst:
        return None
    for e in entries:
        if not (norm_key(inst) == norm_key(e.get("institution", "")) or _companies_match(inst, e.get("institution", ""))):
            continue
        c_level, e_level = degree_level(cand.get("degree")), degree_level(e.get("degree"))
        if c_level and e_level and c_level != e_level:
            # Allow master's vs bachelor's at the same institution to stay separate
            continue
        c_deg, e_deg = norm_ws(cand.get("degree", "")), norm_ws(e.get("degree", ""))
        if c_deg and e_deg and c_level == e_level and similarity(c_deg, e_deg) < 0.5 and not (norm_key(c_deg) in norm_key(e_deg) or norm_key(e_deg) in norm_key(c_deg)):
            # e.g. "B.Tech Computer Science" vs "B.Com" — same level but different programme
            if norm_key(c_deg) != norm_key(e_deg):
                continue
        c_field, e_field = norm_ws(cand.get("field", "")), norm_ws(e.get("field", ""))
        if c_field and e_field:
            if norm_key(c_field) != norm_key(e_field) and similarity(c_field, e_field) < 0.75 and norm_key(c_field) not in norm_key(e_field) and norm_key(e_field) not in norm_key(c_field):
                continue
        return e
    return None


def _match_skill(entries: list[dict], cand: dict) -> dict | None:
    canon = canonical_skill(cand.get("name"))
    if not canon:
        return None
    for e in entries:
        if canonical_skill(e.get("name")) == canon:
            return e
    return None


def _match_named(entries: list[dict], cand: dict, name_field: str = "name", min_sim: float = 0.85) -> dict | None:
    name = cand.get(name_field, "")
    if not name:
        return None
    for e in entries:
        if norm_key(name) == norm_key(e.get(name_field, "")):
            return e
    for e in entries:
        if similarity(name, e.get(name_field, "")) >= min_sim:
            return e
    return None


def _merge_personal(profile: dict, cand: dict, ctx: dict, facts: dict, report: MergeReport) -> None:
    personal = profile["personal"]
    field_passages = cand.get("_field_passages", {})
    for k in PERSONAL_FIELDS:
        v = cand.get(k)
        if _blank(v):
            continue
        merge_scalar(personal, k, v, f"personal.{k}", facts, ctx, report, "personal", k.replace("_", " "), field_passages.get(k))


def _merge_experience(profile: dict, cand_list: list, ctx: dict, facts: dict, report: MergeReport) -> None:
    entries = profile["experience"]
    for cand in cand_list or []:
        cand = dict(cand)
        for k in ("start_date", "end_date"):
            if cand.get(k):
                cand[k] = normalize_date_input(cand[k])
        cand["current"] = bool(cand.get("current"))
        passage = cand.get("_passage") or ""
        fp = cand.get("_field_passages", {})
        existing, _how = _match_experience(entries, cand)
        if existing is None:
            entry = new_experience()
            entry["id"] = new_id("exp_")
            for k in ("company", "title", "employment_type", "location", "start_date", "current"):
                v = cand.get(k)
                if not _blank(v) and v is not False:
                    entry[k] = v
                    facts[f"experience.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("experience", "added")
            _apply_experience_dates(entry, cand, ctx, facts, report, fp, passage, is_new=True)
            for k in EXPERIENCE_ARRAYS:
                before = report.added
                merge_array(entry, k, cand.get(k) or [], f"experience.{entry['id']}.{k}", facts, ctx, report, "experience", k, fp.get(k, passage))
            entries.append(entry)
            report.new_entries.append({"section": "experience", "id": entry["id"], "label": f"{entry.get('title') or 'Role'} at {entry.get('company') or ''}".strip()})
        else:
            eid = existing["id"]
            changed_before = report.updated
            for k in ("company", "title", "employment_type", "location"):
                v = cand.get(k)
                if not _blank(v):
                    merge_scalar(existing, k, v, f"experience.{eid}.{k}", facts, ctx, report, "experience", f"{existing.get('title') or 'Role'} {k.replace('_', ' ')}", fp.get(k, passage))
            if cand.get("start_date"):
                merge_scalar(existing, "start_date", cand["start_date"], f"experience.{eid}.start_date", facts, ctx, report, "experience", f"{existing.get('title') or 'Role'} start date", fp.get("start_date", passage))
            _apply_experience_dates(existing, cand, ctx, facts, report, fp, passage, is_new=False)
            for k in EXPERIENCE_ARRAYS:
                merge_array(existing, k, cand.get(k) or [], f"experience.{eid}.{k}", facts, ctx, report, "experience", k, fp.get(k, passage))
            if report.updated > changed_before:
                report.updated_entries.append({"section": "experience", "id": eid, "label": f"{existing.get('title') or 'Role'} at {existing.get('company') or ''}".strip()})


def _apply_experience_dates(entry: dict, cand: dict, ctx: dict, facts: dict, report: MergeReport, fp: dict, passage: str, is_new: bool) -> None:
    eid = entry["id"]
    order = int(ctx["upload_order"])
    if cand.get("current") is True:
        # A newer resume saying the role is current clears any conflicting past end date.
        end_path = f"experience.{eid}.end_date"
        if entry.get("end_date") and can_override(facts.get(end_path, []), order):
            entry["end_date"] = ""
            facts[end_path] = [_upload_ref(ctx, fp.get("end_date", passage))]
            report.bump("experience", "updated")
            report.conflicts.append({
                "path": end_path, "label": f"{entry.get('title') or 'Role'} end date", "old": "had an end date",
                "new": "Current role", "winner_file": ctx.get("filename"), "winner_upload_id": ctx.get("upload_id"),
                "winner_order": order, "reason": "Latest uploaded resume wins automatically.",
            })
        elif not entry.get("end_date") or can_override(facts.get(end_path, []), order):
            if not entry.get("current") and not is_new:
                report.bump("experience", "updated")
            elif is_new and not entry.get("start_date"):
                report.bump("experience", "added")
        if can_override(facts.get(end_path, []), order):
            entry["current"] = True
            if not facts.get(end_path):
                facts[end_path] = [_upload_ref(ctx, fp.get("end_date", passage))]
    elif cand.get("end_date"):
        res = "unchanged"
        if entry.get("current"):
            entry["current"] = False
        res = merge_scalar(entry, "end_date", cand["end_date"], f"experience.{eid}.end_date", facts, ctx, report, "experience", f"{entry.get('title') or 'Role'} end date", fp.get("end_date", passage))
        if res in ("added", "updated") and entry.get("current") and not cand.get("current"):
            entry["current"] = False


def _merge_projects(profile: dict, cand_list: list, ctx: dict, facts: dict, report: MergeReport) -> None:
    entries = profile["projects"]
    for cand in cand_list or []:
        cand = dict(cand)
        for k in ("start_date", "end_date"):
            if cand.get(k):
                cand[k] = normalize_date_input(cand[k])
        cand["current"] = bool(cand.get("current"))
        passage = cand.get("_passage") or ""
        fp = cand.get("_field_passages", {})
        existing = _match_project(entries, cand)
        if existing is None:
            entry = new_project()
            entry["id"] = new_id("prj_")
            if cand.get("name"):
                entry["name"] = cand["name"]
                facts[f"project.{entry['id']}.name"] = [_upload_ref(ctx, fp.get("name", passage))]
                report.bump("projects", "added")
            for k in ("start_date", "end_date", "current"):
                v = cand.get(k)
                if not _blank(v) and v is not False and not (k == "end_date" and cand.get("current")):
                    entry[k] = v
                    facts[f"project.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("projects", "added")
            for k in ("description", "problem", "contribution", "challenges", "solution", "results", "link", "organization"):
                v = cand.get(k)
                if not _blank(v):
                    entry[k] = v
                    facts[f"project.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("projects", "added")
            merge_array(entry, "tools", cand.get("tools") or [], f"project.{entry['id']}.tools", facts, ctx, report, "projects", "tools", fp.get("tools", passage))
            entries.append(entry)
            report.new_entries.append({"section": "projects", "id": entry["id"], "label": entry.get("name") or "Project"})
        else:
            pid = existing["id"]
            changed_before = report.updated
            for k in ("name",):
                if not _blank(cand.get(k)):
                    merge_scalar(existing, k, cand[k], f"project.{pid}.{k}", facts, ctx, report, "projects", f"Project {cand[k]}", fp.get(k, passage))
            for k in ("start_date", "end_date"):
                if not _blank(cand.get(k)):
                    merge_scalar(existing, k, cand[k], f"project.{pid}.{k}", facts, ctx, report, "projects", f"{existing.get('name') or 'Project'} {k.replace('_', ' ')}", fp.get(k, passage))
            order = int(ctx["upload_order"])
            if cand.get("current") and can_override(facts.get(f"project.{pid}.end_date", []), order):
                existing["current"] = True
                if existing.get("end_date"):
                    existing["end_date"] = ""
                    facts[f"project.{pid}.end_date"] = [_upload_ref(ctx, fp.get("end_date", passage))]
            elif cand.get("end_date"):
                existing["current"] = False
                existing["current"] = False
            for k in ("description", "problem", "contribution", "challenges", "solution", "results", "link", "organization"):
                v = cand.get(k)
                if not _blank(v):
                    merge_scalar(existing, k, v, f"project.{pid}.{k}", facts, ctx, report, "projects", f"{existing.get('name') or 'Project'} {k}", fp.get(k, passage))
            merge_array(existing, "tools", cand.get("tools") or [], f"project.{pid}.tools", facts, ctx, report, "projects", "tools", fp.get("tools", passage))
            if report.updated > changed_before:
                report.updated_entries.append({"section": "projects", "id": pid, "label": existing.get("name") or "Project"})


def _merge_education(profile: dict, cand_list: list, ctx: dict, facts: dict, report: MergeReport) -> None:
    entries = profile["education"]
    for cand in cand_list or []:
        cand = dict(cand)
        for k in ("start_date", "end_date"):
            if cand.get(k):
                cand[k] = normalize_date_input(cand[k])
        passage = cand.get("_passage") or ""
        fp = cand.get("_field_passages", {})
        existing = _match_education(entries, cand)
        if existing is None:
            entry = new_education()
            entry["id"] = new_id("edu_")
            for k in ("institution", "degree", "field", "grade", "location"):
                v = cand.get(k)
                if not _blank(v):
                    entry[k] = v
                    facts[f"education.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("education", "added")
            for k in ("start_date", "end_date"):
                if not _blank(cand.get(k)):
                    entry[k] = cand[k]
                    facts[f"education.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("education", "added")
            if cand.get("current") or cand.get("expected"):
                entry["current"] = True
                entry["expected"] = bool(cand.get("expected", True))
            merge_array(entry, "achievements", cand.get("achievements") or [], f"education.{entry['id']}.achievements", facts, ctx, report, "education", "achievements", fp.get("achievements", passage))
            entries.append(entry)
            report.new_entries.append({"section": "education", "id": entry["id"], "label": f"{entry.get('degree') or 'Education'} {entry.get('institution') or ''}".strip()})
        else:
            eid = existing["id"]
            changed_before = report.updated
            for k in ("institution", "degree", "field", "grade", "location", "start_date", "end_date"):
                v = cand.get(k)
                if not _blank(v):
                    merge_scalar(existing, k, v, f"education.{eid}.{k}", facts, ctx, report, "education", f"{existing.get('institution') or 'Education'} {k.replace('_', ' ')}", fp.get(k, passage))
            order = int(ctx["upload_order"])
            end_path = f"education.{eid}.end_date"
            if (cand.get("expected") or cand.get("current")) and can_override(facts.get(end_path, []), order):
                existing["expected"] = bool(cand.get("expected", True))
                existing["current"] = True
            elif cand.get("end_date") and not cand.get("expected") and can_override(facts.get(end_path, []), order):
                # Newer resume says the qualification is complete
                existing["expected"] = False
                existing["current"] = False
            merge_array(existing, "achievements", cand.get("achievements") or [], f"education.{eid}.achievements", facts, ctx, report, "education", "achievements", fp.get("achievements", passage))
            if report.updated > changed_before:
                report.updated_entries.append({"section": "education", "id": eid, "label": f"{existing.get('degree') or 'Education'} {existing.get('institution') or ''}".strip()})


def _merge_skills(profile: dict, cand_list: list, ctx: dict, facts: dict, report: MergeReport) -> None:
    entries = profile["skills"]
    for cand in cand_list or []:
        name = cand.get("name") or ""
        canon = canonical_skill(name)
        if not canon:
            continue
        passage = cand.get("_passage") or ""
        existing = _match_skill(entries, cand)
        if existing is None:
            entry = new_skill(name=skill_display_name(canon))
            entry["id"] = new_id("skl_")
            facts[f"skill.{entry['id']}.name"] = [_upload_ref(ctx, passage)]
            report.bump("skills", "added")
            for k in ("proficiency", "years_experience"):
                v = cand.get(k)
                if not _blank(v):
                    entry[k] = v
                    facts[f"skill.{entry['id']}.{k}"] = [_upload_ref(ctx, passage)]
                    report.bump("skills", "added")
            entries.append(entry)
            report.new_entries.append({"section": "skills", "id": entry["id"], "label": entry["name"]})
        else:
            sid = existing["id"]
            # Display name: prefer the newest upload's spelling only when it is a recognisable variant
            if not _blank(cand.get("name")) and canonical_skill(cand["name"]) == canon:
                display = skill_display_name(canon)
                if existing.get("name") != display and int(ctx["upload_order"]) >= max([r.get("upload_order", 0) for r in facts.get(f"skill.{sid}.name", []) if not r.get("manual")] or [0]):
                    existing["name"] = display
                    facts[f"skill.{sid}.name"] = [_upload_ref(ctx, passage)]
            for k in ("proficiency", "years_experience"):
                v = cand.get(k)
                if not _blank(v):
                    merge_scalar(existing, k, v, f"skill.{sid}.{k}", facts, ctx, report, "skills", f"{existing.get('name')} {k.replace('_', ' ')}", passage)
            # unchanged already counted? count once per skill seen
            if not any(c["path"] == f"skill.{sid}.proficiency" for c in []):
                pass


def _merge_certifications(profile: dict, cand_list: list, ctx: dict, facts: dict, report: MergeReport) -> None:
    entries = profile["certifications"]
    for cand in cand_list or []:
        if _blank(cand.get("name")):
            continue
        passage = cand.get("_passage") or ""
        fp = cand.get("_field_passages", {})
        existing = _match_named(entries, cand, "name", 0.86)
        if existing is None:
            entry = new_certification()
            entry["id"] = new_id("crt_")
            entry["name"] = cand["name"]
            facts[f"certification.{entry['id']}.name"] = [_upload_ref(ctx, fp.get("name", passage))]
            report.bump("certifications", "added")
            for k in ("issuer", "issue_date", "expiration_date", "credential_url"):
                v = cand.get(k)
                if not _blank(v):
                    if k in ("issue_date", "expiration_date"):
                        v = normalize_date_input(v)
                    entry[k] = v
                    facts[f"certification.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("certifications", "added")
            entries.append(entry)
            report.new_entries.append({"section": "certifications", "id": entry["id"], "label": entry["name"]})
        else:
            cid = existing["id"]
            changed_before = report.updated
            for k in ("name", "issuer", "issue_date", "expiration_date", "credential_url"):
                v = cand.get(k)
                if not _blank(v):
                    if k in ("issue_date", "expiration_date"):
                        v = normalize_date_input(v)
                    merge_scalar(existing, k, v, f"certification.{cid}.{k}", facts, ctx, report, "certifications", f"{existing.get('name')} {k.replace('_', ' ')}", fp.get(k, passage))
            if report.updated > changed_before:
                report.updated_entries.append({"section": "certifications", "id": cid, "label": existing.get("name") or "Certification"})


def _merge_achievements(profile: dict, cand_list: list, ctx: dict, facts: dict, report: MergeReport) -> None:
    entries = profile["achievements"]
    for cand in cand_list or []:
        if _blank(cand.get("name")) and _blank(cand.get("description")):
            continue
        passage = cand.get("_passage") or ""
        fp = cand.get("_field_passages", {})
        existing = _match_named(entries, cand, "name", 0.86) if not _blank(cand.get("name")) else None
        if existing is None and not _blank(cand.get("description")):
            existing = _match_named(entries, cand, "description", 0.85)
        if existing is None:
            entry = new_achievement()
            entry["id"] = new_id("ach_")
            for k in ACHIEVEMENT_SCALARS:
                v = cand.get(k)
                if not _blank(v):
                    if k == "date":
                        v = normalize_date_input(v)
                    entry[k] = v
                    facts[f"achievement.{entry['id']}.{k}"] = [_upload_ref(ctx, fp.get(k, passage))]
                    report.bump("achievements", "added")
            entries.append(entry)
            report.new_entries.append({"section": "achievements", "id": entry["id"], "label": entry.get("name") or entry.get("description", "")[:60]})
        else:
            aid = existing["id"]
            changed_before = report.updated
            for k in ACHIEVEMENT_SCALARS:
                v = cand.get(k)
                if not _blank(v):
                    if k == "date":
                        v = normalize_date_input(v)
                    merge_scalar(existing, k, v, f"achievement.{aid}.{k}", facts, ctx, report, "achievements", f"{existing.get('name') or 'Achievement'} {k}", fp.get(k, passage))
            if report.updated > changed_before:
                report.updated_entries.append({"section": "achievements", "id": aid, "label": existing.get("name") or "Achievement"})


def _merge_additional(profile: dict, cand: dict, ctx: dict, facts: dict, report: MergeReport) -> None:
    for lst in ADDITIONAL_LISTS:
        entries = profile["additional"].setdefault(lst, [])
        for cand_item in (cand or {}).get(lst, []) or []:
            if _blank(cand_item.get("name")) and _blank(cand_item.get("description")):
                continue
            passage = cand_item.get("_passage") or ""
            field_names = ("name", "description", "date", "issuer", "url", "proficiency")
            existing = _match_named(entries, cand_item, "name", 0.86) if not _blank(cand_item.get("name")) else None
            if existing is None and not _blank(cand_item.get("description")):
                existing = _match_named(entries, cand_item, "description", 0.85)
            if existing is None:
                entry = new_additional_item()
                entry["id"] = new_id("add_")
                for k in field_names:
                    v = cand_item.get(k)
                    if not _blank(v):
                        if k == "date":
                            v = normalize_date_input(v)
                        entry[k] = v
                        facts[f"additional.{lst}.{entry['id']}.{k}"] = [_upload_ref(ctx, passage)]
                        report.bump("additional", "added")
                entries.append(entry)
                report.new_entries.append({"section": f"additional.{lst}", "id": entry["id"], "label": entry.get("name") or entry.get("description", "")[:50]})
            else:
                iid = existing["id"]
                changed_before = report.updated
                for k in field_names:
                    v = cand_item.get(k)
                    if not _blank(v):
                        if k == "date":
                            v = normalize_date_input(v)
                        merge_scalar(existing, k, v, f"additional.{lst}.{iid}.{k}", facts, ctx, report, "additional", f"{existing.get('name') or lst} {k}", passage)
                if report.updated > changed_before:
                    report.updated_entries.append({"section": f"additional.{lst}", "id": iid, "label": existing.get("name") or lst})


def link_projects_to_experiences(profile: dict) -> None:
    """Attach standalone projects to a matching role when the organisation/company is known."""
    d = ensure_profile_shape(profile, copy_data=False)
    for p in d["projects"]:
        if p.get("experience_id"):
            continue
        org = p.get("organization") or ""
        if not org:
            continue
        for e in d["experience"]:
            if _companies_match(org, e.get("company", "")):
                p["experience_id"] = e["id"]
                break


def merge_extraction(profile_data: dict, extracted: dict, upload_ctx: dict) -> tuple[dict, MergeReport]:
    """Merge extracted facts into a copy-free profile dict.

    upload_ctx: {upload_id, filename, upload_order, passage}
    Returns (new_profile_dict, report). Extracted facts never remove existing facts.
    """
    profile = ensure_profile_shape(profile_data)
    profile = copy.deepcopy(profile)
    facts = profile.setdefault("facts", {})
    report = MergeReport()
    ctx = dict(upload_ctx)
    order = int(ctx["upload_order"])
    ctx["passage"] = ctx.get("passage") or ""

    _merge_personal(profile, extracted.get("personal", {}), ctx, facts, report)
    _merge_experience(profile, extracted.get("experience", []), ctx, facts, report)
    _merge_projects(profile, extracted.get("projects", []), ctx, facts, report)
    _merge_education(profile, extracted.get("education", []), ctx, facts, report)
    _merge_skills(profile, extracted.get("skills", []), ctx, facts, report)
    _merge_certifications(profile, extracted.get("certifications", []), ctx, facts, report)
    _merge_achievements(profile, extracted.get("achievements", []), ctx, facts, report)
    _merge_additional(profile, extracted.get("additional", {}), ctx, facts, report)

    link_projects_to_experiences(profile)
    prune_skill_links(profile)
    refresh_skill_links(profile)

    # Deduplicate arrays / skills as a safety net
    for e in profile["experience"]:
        for k in EXPERIENCE_ARRAYS:
            e[k] = dedupe_strings(list(e.get(k) or []))
    for e in profile["projects"]:
        e["tools"] = dedupe_strings(list(e.get("tools") or []))
    for e in profile["education"]:
        e["achievements"] = dedupe_strings(list(e.get("achievements") or []))

    skipped = extracted.get("skipped_sections") or []
    for s in skipped:
        report.notes.append(f"Skipped section: {s}")
    if not (extracted.get("experience") or extracted.get("projects") or extracted.get("education") or extracted.get("skills") or extracted.get("certifications") or extracted.get("achievements")):
        report.notes.append("No clearly identified career facts were found in this file. You can paste text or add details manually.")
    return profile, report


def reset_after_all_uploads_deleted(profile_data: dict) -> dict:
    """No-op helper retained for API symmetry."""
    return ensure_profile_shape(profile_data)
