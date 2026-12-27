from __future__ import annotations

import re
from typing import Any, Iterator

from .textutil import norm_ws

TEMPLATES: dict[str, dict] = {
    "ats_simple": {
        "id": "ats_simple", "name": "ATS Simple", "description": "Plain single-column layout with standard headings — the safest choice for applicant tracking systems.",
        "ats_friendly": True, "font": "Helvetica", "heading_font": "Helvetica-Bold", "accent": "#111111",
        "heading_case": "upper", "heading_rule": False, "header_align": "left", "header_band": False,
        "body_size": 10.0, "name_size": 20.0, "heading_size": 11.0, "line_height": 1.28, "margin": 42.0, "bullet": "-",
        "divider": False, "serif": False,
    },
    "classic": {
        "id": "classic", "name": "Classic", "description": "Timeless single-column resume with a centred header and clear section rules.",
        "ats_friendly": True, "font": "Helvetica", "heading_font": "Helvetica-Bold", "accent": "#1f3a5f",
        "heading_case": "upper", "heading_rule": True, "header_align": "center", "header_band": False,
        "body_size": 10.0, "name_size": 22.0, "heading_size": 11.0, "line_height": 1.3, "margin": 44.0, "bullet": "•",
        "divider": False, "serif": False,
    },
    "modern": {
        "id": "modern", "name": "Modern", "description": "Left-aligned header with a colour accent line and clean sans-serif type.",
        "ats_friendly": True, "font": "Helvetica", "heading_font": "Helvetica-Bold", "accent": "#0f766e",
        "heading_case": "title", "heading_rule": True, "header_align": "left", "header_band": False,
        "body_size": 10.0, "name_size": 24.0, "heading_size": 11.5, "line_height": 1.32, "margin": 42.0, "bullet": "•",
        "divider": False, "serif": False,
    },
    "professional": {
        "id": "professional", "name": "Professional", "description": "Balanced business style with understated navy accents and crisp hierarchy.",
        "ats_friendly": True, "font": "Helvetica", "heading_font": "Helvetica-Bold", "accent": "#1e3a8a",
        "heading_case": "upper", "heading_rule": True, "header_align": "left", "header_band": False,
        "body_size": 10.0, "name_size": 22.0, "heading_size": 11.0, "line_height": 1.3, "margin": 46.0, "bullet": "•",
        "divider": False, "serif": False,
    },
    "minimal": {
        "id": "minimal", "name": "Minimal", "description": "Lots of white space, restrained grey headings and a quiet single-column layout.",
        "ats_friendly": True, "font": "Helvetica", "heading_font": "Helvetica-Bold", "accent": "#374151",
        "heading_case": "upper", "heading_rule": False, "header_align": "left", "header_band": False,
        "body_size": 10.0, "name_size": 20.0, "heading_size": 10.5, "line_height": 1.36, "margin": 54.0, "bullet": "–",
        "divider": False, "serif": False,
    },
    "creative": {
        "id": "creative", "name": "Creative", "description": "Colour-block header band and expressive accent while keeping a single readable column.",
        "ats_friendly": False, "font": "Helvetica", "heading_font": "Helvetica-Bold", "accent": "#7c3aed",
        "heading_case": "title", "heading_rule": False, "header_align": "left", "header_band": True,
        "body_size": 10.0, "name_size": 24.0, "heading_size": 11.5, "line_height": 1.32, "margin": 40.0, "bullet": "•",
        "divider": False, "serif": False,
    },
    "executive": {
        "id": "executive", "name": "Executive", "description": "Serif typography with refined rules — suited to senior and leadership resumes.",
        "ats_friendly": True, "font": "Times-Roman", "heading_font": "Times-Bold", "accent": "#3f2d1d",
        "heading_case": "upper", "heading_rule": True, "header_align": "center", "header_band": False,
        "body_size": 10.5, "name_size": 24.0, "heading_size": 12.0, "line_height": 1.3, "margin": 46.0, "bullet": "•",
        "divider": False, "serif": True,
    },
}
TEMPLATE_ORDER = ["ats_simple", "classic", "modern", "professional", "minimal", "creative", "executive"]
DEFAULT_TEMPLATE = "classic"


def template_info(template_id: str) -> dict:
    t = TEMPLATES.get(template_id) or TEMPLATES[DEFAULT_TEMPLATE]
    return dict(t)


def resolve_template(template_id: str | None) -> str:
    if template_id and template_id in TEMPLATES:
        return template_id
    return DEFAULT_TEMPLATE


def list_templates() -> list[dict]:
    return [dict(TEMPLATES[t]) for t in TEMPLATE_ORDER]


def iter_sections(content: dict) -> Iterator[dict]:
    for s in content.get("sections", []) or []:
        if isinstance(s, dict):
            yield s


def get_section(content: dict, section_id: str) -> dict | None:
    for s in iter_sections(content):
        if s.get("id") == section_id or s.get("type") == section_id:
            return s
    return None


def section_has_content(section: dict) -> bool:
    t = section.get("type")
    if t == "summary":
        return bool(norm_ws(section.get("text", "")))
    if t in ("experience", "projects", "education", "certifications", "achievements", "additional"):
        for e in section.get("entries", []) or []:
            if not isinstance(e, dict):
                continue
            if e.get("hidden"):
                continue
            if any(norm_ws(str(e.get(k, ""))) for k in ("title", "company", "name", "institution", "degree", "text", "description", "institution")):
                return True
            if any(e.get(k) for k in ("bullets", "items", "details")):
                return True
        return False
    if t == "skills":
        if section.get("items"):
            return True
        return any(g.get("items") for g in section.get("groups", []) or [])
    return bool(section.get("text"))


def entry_display_line(section_type: str, entry: dict) -> str:
    if section_type == "experience":
        left = " ".join(x for x in [entry.get("title", ""), entry.get("employment_type", "")] if x)
        return " | ".join(x for x in [left, entry.get("company", ""), entry.get("location", "")] if x)
    if section_type == "projects":
        left = entry.get("name", "")
        return " | ".join(x for x in [left, entry.get("context", ""), entry.get("dates", "")] if x)
    if section_type == "education":
        left = " ".join(x for x in [entry.get("degree", ""), entry.get("institution", "")] if x)
        return " | ".join(x for x in [left, entry.get("dates", ""), entry.get("grade", "")] if x)
    if section_type in ("certifications",):
        left = entry.get("name", "")
        return " | ".join(x for x in [left, entry.get("issuer", ""), entry.get("dates", "")] if x)
    if section_type == "achievements":
        return entry.get("text", "")
    if section_type == "additional":
        return entry.get("text", "")
    return ""


def entry_bullets(section_type: str, entry: dict) -> list[dict]:
    if section_type in ("experience", "projects"):
        return [b for b in (entry.get("bullets") or []) if isinstance(b, dict) and norm_ws(b.get("text", ""))]
    if section_type == "education":
        return [{"id": f"d_{i}", "text": t, "evidence": entry.get("evidence", [])} for i, t in enumerate(entry.get("details") or []) if norm_ws(str(t))]
    if section_type == "additional":
        return [{"id": f"i_{i}", "text": t, "evidence": entry.get("evidence", [])} for i, t in enumerate(entry.get("items") or []) if norm_ws(str(t))]
    return []


def iter_bullets(content: dict) -> Iterator[dict]:
    """Yield every bullet-like item with its location."""
    for section in iter_sections(content):
        st = section.get("type")
        sid = section.get("id")
        for entry in section.get("entries", []) or []:
            if not isinstance(entry, dict) or entry.get("hidden"):
                continue
            for i, b in enumerate(entry_bullets(st, entry)):
                yield {
                    "text": b.get("text", ""),
                    "bullet_id": b.get("id"),
                    "section_id": sid,
                    "section_type": st,
                    "section_heading": section.get("heading", ""),
                    "entry_id": entry.get("id"),
                    "entry_label": entry_display_line(st, entry),
                    "index": i,
                    "evidence": b.get("evidence", []),
                }


def visible_contact(content: dict) -> dict:
    c = content.get("contact") or {}
    vis = c.get("visible") or {}
    out: dict[str, Any] = {"name": c.get("name", "") or "", "links": []}
    for k in ("email", "phone", "location"):
        v = c.get(k, "")
        if v and vis.get(k, True) is not False:
            out[k] = v
    label_map = {"linkedin": "LinkedIn", "github": "GitHub", "portfolio": "Portfolio", "website": "Website"}
    for link in c.get("links") or []:
        key = link.get("key") or (link.get("label", "").lower())
        if vis.get(key, True) is False:
            continue
        if link.get("url"):
            out["links"].append({"label": link.get("label") or label_map.get(key, "Link"), "url": link.get("url"), "key": key})
    for key, label in label_map.items():
        if c.get(key) and vis.get(key, True) is not False and not any(l.get("key") == key for l in out["links"]):
            out["links"].append({"label": label, "url": c[key], "key": key})
    return out


def content_text(content: dict, include_contact: bool = True) -> str:
    parts: list[str] = []
    if include_contact:
        c = visible_contact(content)
        parts.extend(x for x in [c.get("name", ""), c.get("email", ""), c.get("phone", ""), c.get("location", "")] if x)
        parts.extend(f"{l.get('label', '')}: {l.get('url', '')}" for l in c.get("links", []))
    for section in iter_sections(content):
        if section.get("hidden"):
            continue
        parts.append(section.get("heading", ""))
        st = section.get("type")
        if st == "summary":
            parts.append(section.get("text", ""))
        elif st == "skills":
            for g in section.get("groups") or []:
                parts.append(g.get("label", ""))
                parts.extend(g.get("items") or [])
            parts.extend(section.get("items") or [])
        else:
            for entry in section.get("entries", []) or []:
                if entry.get("hidden"):
                    continue
                parts.append(entry_display_line(st, entry))
                for k in ("context", "grade"):
                    if entry.get(k) and st in ("projects", "education"):
                        parts.append(str(entry[k]))
                for b in entry_bullets(st, entry):
                    parts.append(b.get("text", ""))
    return "\n".join(p for p in parts if p and str(p).strip())


def draft_skill_names(content: dict) -> list[str]:
    names: list[str] = []
    sec = get_section(content, "seq_skills") or get_section(content, "skills")
    if not sec:
        return names
    for item in sec.get("items") or []:
        if isinstance(item, str) and item.strip():
            names.append(item.strip())
    for g in sec.get("groups") or []:
        for item in g.get("items") or []:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
    return list(dict.fromkeys(names))


def used_evidence_refs(content: dict) -> list[str]:
    refs: list[str] = []
    for section in iter_sections(content):
        if section.get("type") in ("experience", "projects", "certifications", "achievements", "additional"):
            for entry in section.get("entries", []) or []:
                for b in entry.get("bullets") or []:
                    refs.extend(b.get("evidence") or [])
        if section.get("type") == "summary":
            refs.extend(section.get("evidence") or [])
        if section.get("type") == "skills":
            for g in section.get("groups") or []:
                for item in g.get("items") or []:
                    if isinstance(item, dict):
                        refs.extend(item.get("evidence") or [])
    return list(dict.fromkeys(r for r in refs if isinstance(r, str)))


def collect_section_text(section: dict) -> str:
    """Plain text for a single section (used for suggestions, diff previews and chat context)."""
    tmp = {"contact": {}, "sections": [section]}
    return content_text(tmp, include_contact=False)
