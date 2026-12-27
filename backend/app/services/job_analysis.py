from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..models import new_id
from .content import content_text, draft_skill_names, get_section, iter_bullets, iter_sections, visible_contact
from .merge import degree_level
from .profile_store import (
    ensure_profile_shape,
    experience_display,
    experience_text,
    project_text,
    project_display,
)
from .textutil import (
    RELATED_SKILLS,
    aliases_for,
    canonical_skill,
    content_words,
    find_skills_in_text,
    norm,
    norm_key,
    norm_ws,
    parse_single_date,
    skill_display_name,
    tokens,
    word_in,
    years_months_label,
)

RULE_VERSION = "2026.1"

# ---------------------------------------------------------------------------
# URL fetching
# ---------------------------------------------------------------------------

BLOCKED_HOST_RE = re.compile(r"^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\[?::1\]?|169\.254\.|metadata\.)", re.IGNORECASE)


def fetch_job_from_url(url: str, timeout: float = 12.0, max_bytes: int = 2_000_000) -> dict:
    """Fetch a public job posting and extract its readable text. Never raises."""
    url = (url or "").strip()
    if not url:
        return {"ok": False, "error": "No URL was provided.", "fetch_status": "fetch_failed"}
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    try:
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").lower()
        if not host or "." not in host and host != "localhost":
            return {"ok": False, "error": "That does not look like a valid public URL.", "fetch_status": "fetch_failed", "source_url": url}
        if BLOCKED_HOST_RE.match(host):
            return {"ok": False, "error": "This URL points to a private or local address and cannot be fetched.", "fetch_status": "fetch_failed", "source_url": url}
    except Exception:
        return {"ok": False, "error": "That does not look like a valid public URL.", "fetch_status": "fetch_failed", "source_url": url}

    try:
        import httpx

        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; ResumeBuilderBot/1.0; +https://example.invalid/bot)",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers, max_redirects=5) as client:
            resp = client.get(url)
        content_type = resp.headers.get("content-type", "").lower()
        if resp.status_code >= 400:
            return {"ok": False, "error": f"The job page returned HTTP {resp.status_code}. The listing may be expired or private — paste the job description instead.", "fetch_status": "fetch_failed", "source_url": str(resp.url)}
        raw = resp.content[:max_bytes]
        if "pdf" in content_type:
            from .parsing import extract_document

            extracted = extract_document(raw, "pdf")
            text = extracted.text
            title, employer = "", ""
            if extracted.status == "unreadable":
                return {"ok": False, "error": "The linked PDF could not be read. Paste the job description instead.", "fetch_status": "fetch_failed", "source_url": str(resp.url)}
        else:
            html = raw.decode(resp.encoding or "utf-8", errors="replace") if resp.encoding else raw.decode("utf-8", errors="replace")
            parsed = _parse_job_html(html, str(resp.url))
            text, title, employer = parsed["text"], parsed["title"], parsed["employer"]
        if len(norm_ws(text)) < 60:
            return {"ok": False, "error": "The page did not contain enough readable job text (it may require sign-in or load content with JavaScript). Paste the job description instead.", "fetch_status": "fetch_failed", "source_url": str(resp.url)}
        return {"ok": True, "raw_text": text[:30000], "title": title, "employer": employer, "source_url": str(resp.url), "fetch_status": "fetched", "error": None}
    except Exception as exc:
        friendly = "The job page could not be reached"
        name = type(exc).__name__.lower()
        if "timeout" in name:
            friendly = "The job page timed out"
        return {"ok": False, "error": f"{friendly}. The listing may be expired or blocking automated access — paste the job description instead.", "fetch_status": "fetch_failed", "source_url": url}


def _text_from_html(html: str) -> str:  # pragma: no cover - trivial
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _parse_job_html(html: str, url: str) -> dict:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", "html.parser")
    title = ""
    employer = ""
    # JSON-LD JobPosting first
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "")
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph_val = item.get("@graph")
            graph = graph_val if isinstance(graph_val, list) else [item]
            for node in graph:
                if not isinstance(node, dict):
                    continue
                types = node.get("@type")
                types = types if isinstance(types, list) else [types]
                if any(str(t).lower() == "jobposting" for t in types if t):
                    title = norm_ws(str(node.get("title") or "")) or title
                    org = node.get("hiringOrganization")
                    if isinstance(org, dict):
                        employer = norm_ws(str(org.get("name") or "")) or employer
                    elif isinstance(org, str):
                        employer = norm_ws(org) or employer
                    desc_html = str(node.get("description") or "")
                    if desc_html:
                        desc_soup = BeautifulSoup(desc_html, "html.parser")
                        for tag in desc_soup(["script", "style"]):
                            tag.decompose()
                        desc_text = desc_soup.get_text("\n", strip=True)
                        if len(desc_text) > 80:
                            # Include any extra fields that matter
                            extras = []
                            for key in ("qualifications", "responsibilities", "skills", "experienceRequirements", "educationRequirements"):
                                val = node.get(key)
                                if isinstance(val, str) and val.strip():
                                    extras.append(re.sub(r"<[^>]+>", " ", val).strip())
                            body = desc_text + ("\n" + "\n".join(extras) if extras else "")
                            plain = _page_main_text(soup)
                            return {"text": body if len(body) > len(plain) * 0.6 else (plain or body), "title": title, "employer": employer}
    # Fallback: readable page text
    title_tag = soup.find("title")
    page_title = norm_ws(title_tag.get_text(" ", strip=True)) if title_tag else ""
    h1 = soup.find("h1")
    h1_text = norm_ws(h1.get_text(" ", strip=True)) if h1 else ""
    text = _page_main_text(soup)
    if not title:
        title = h1_text or _title_from_page_title(page_title)
    if not employer:
        employer = _employer_from_title(page_title) or _employer_from_text(text)
    return {"text": text, "title": title[:200], "employer": employer[:200]}


def _page_main_text(soup) -> str:
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer"]):
        tag.decompose()
    candidates = []
    for sel in ["main", "article", '[role="main"]', "#content", ".job-description", '[class*="job-description"]', '[class*="jobDescription"]', '[data-testid*="job"]']:
        try:
            for el in soup.select(sel):
                t = el.get_text("\n", strip=True)
                if len(t) > len(candidates[0] if candidates else ""):
                    candidates = [t]
        except Exception:
            continue
    body_text = soup.get_text("\n", strip=True)
    text = candidates[0] if candidates and len(candidates[0]) > 200 else body_text
    lines = [norm_ws(l) for l in text.splitlines()]
    # Preserve bullets and paragraph breaks, drop short nav noise duplicates
    out = []
    seen = set()
    for l in lines:
        if not l:
            continue
        if len(l) < 3 and not re.match(r"^[•\-*]$", l):
            continue
        key = l.lower()
        if key in seen and len(l) < 80:
            continue
        seen.add(key)
        out.append(l)
    return "\n".join(out)[:40000]


def _title_from_page_title(page_title: str) -> str:
    if not page_title:
        return ""
    part = re.split(r"\s*[|\-–—:]\s*", page_title)[0].strip()
    return part[:200]


def _employer_from_title(page_title: str) -> str:
    if not page_title:
        return ""
    m = re.search(r"\bat\s+([A-Z][A-Za-z0-9&.,'\- ]{2,60})", page_title)
    if m:
        return m.group(1).strip(" -|")
    parts = [p.strip() for p in re.split(r"\s*[|\-–—]\s*", page_title) if p.strip()]
    if len(parts) >= 3:
        for p in parts[1:]:
            if p.lower() not in ("careers", "jobs", "job", "hiring", "apply", "join us", "remote", "full-time"):
                return p
    return ""


def _employer_from_text(text: str) -> str:
    m = re.search(r"(?:^|\n)\s*(?:Company|Employer|Organization)\s*[:\-]\s*([^\n]{2,80})", text or "", re.IGNORECASE)
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------------------
# Requirement extraction
# ---------------------------------------------------------------------------

MODE_HEADINGS: list[tuple[str, str]] = [
    ("preferred", r"(preferred|nice[\s\-]to[\s\-]have|bonus|good[\s\-]to[\s\-]have|desired|desirable|plus(es)?|added advantage|preferred qualifications?|preferred skills?)"),
    ("required", r"(requirements?|qualifications?|must[\s\-]have|must[\s\-]haves|what\s+you(?:'ll)?\s+(?:need|bring)|what\s+we(?:'re)?\s+looking\s+for|who\s+you\s+are|basic qualifications?|minimum qualifications?|required\s+skills?|skills?\s*(?:&|and)\s*experience|experience\s*(?:&|and)\s*skills|what\s+you\s+need|your\s+profile|about\s+you|key\s+skills?|required)"),
    ("duty", r"(responsibilities|responsibility|what\s+you(?:'ll)?\s+(?:do|be\s+doing)|duties|the\s+role|role\s+overview|day[\s\-]to[\s\-]day|your\s+impact|what\s+the\s+role\s+involves|job\s+description|description|the\s+opportunity|about\s+the\s+role|key\s+responsibilities)"),
    ("ignore", r"(benefits?|perks?|what\s+we\s+offer|why\s+(?:join|work\s+with)|about\s+(?:us|the\s+company|our\s+company|our\s+team)|equal\s+opportunity|compensation|salary|our\s+culture|life\s+at|how\s+we\s+work|our\s+values|awards?\s*(?:&|and)\s*recognition|diversity|inclusion)"),
]
REQ_KEYWORDS_RE = re.compile(
    r"\b(experience|experienced|proficien|familiar|knowledge|expertise|skilled|years?|degree|bachelor|master|phd|diploma|certif|licen[sc]e|must|required|hands[\s\-]on|background|ability|strong|solid|understanding|working with|working knowledge|track record|proven|demonstrated|exposure|skilled in|competen)\b",
    re.IGNORECASE,
)
DUTY_VERBS = {
    "build", "design", "develop", "own", "lead", "manage", "maintain", "create", "implement", "collaborate", "partner",
    "drive", "deliver", "improve", "optimize", "optimise", "scale", "architect", "migrate", "automate", "monitor",
    "analyze", "analyse", "support", "contribute", "define", "execute", "coordinate", "mentor", "review", "write",
    "deploy", "operate", "ensure", "work", "help", "ship", "integrate", "configure", "troubleshoot", "research",
    "present", "communicate", "translate", "champion", "establish", "set", "run", "grow", "identify", "evaluate",
}
VAGUE_SLOGAN_PATTERNS = [
    r"fast[\s\-]paced", r"wear many hats", r"rockstar", r"ninja", r"passionate", r"self[\s\-]starter", r"team player",
    r"hit the ground running", r"think outside the box", r"go[\s\-]getter", r"dynamic environment", r"great culture",
    r"competitive (salary|pay|compensation)", r"equal opportunity", r"all qualified applicants", r"without regard to",
    r"work hard,? play hard", r"family", r"fun environment", r"unlimited pto", r"stock options", r"health insurance",
    r"401\(k\)", r"paid time off", r"flexible (working )?hours", r"wellness", r"parental leave", r"learning stipend",
]
ADMIN_PATTERNS = [
    r"authori[sz]ed to work", r"work authori[sz]ation", r"visa sponsorship", r"sponsorship", r"background check",
    r"drug (screen|test)", r"relocat(e|ion)", r"willing to travel", r"ability to travel", r"onsite (in|at)", r"in[\s\-]office",
    r"security clearance", r"equal opportunity", r"eeo", r"how to apply", r"apply (now|here|today)", r"references? upon request",
]
DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "fintech": ["fintech", "payments", "banking", "lending", "trading", "financial services", "neobank", "insurtech", "wealth"],
    "healthcare": ["healthcare", "health tech", "healthtech", "clinical", "hospital", "medical", "ehr", "pharma", "patient", "telehealth"],
    "e-commerce": ["e-commerce", "ecommerce", "e commerce", "marketplace", "retail", "checkout", "cart", "online store"],
    "edtech": ["edtech", "education technology", "e-learning", "elearning", "lms", "online learning"],
    "saas": ["saas", "b2b software", "subscription software"],
    "logistics": ["logistics", "supply chain", "shipping", "last-mile", "fleet", "delivery network"],
    "gaming": ["gaming", "video games", "game studio", "mobile games"],
    "insurance": ["insurance", "insurtech", "underwriting", "claims"],
    "adtech": ["adtech", "advertising technology", "programmatic advertising", "martech"],
    "media": ["streaming", "media", "content platform", "publishing"],
    "hr tech": ["hr tech", "recruiting", "talent acquisition", "hris"],
    "cybersecurity": ["cybersecurity", "cyber security", "infosec", "security operations", "threat"],
}
EDUCATION_LEVEL_WORDS = [
    ("phd", r"\b(ph\.?\s?d|doctorate|doctoral)\b"),
    ("master", r"\b(master'?s?|m\.?\s?tech|m\.?\s?s\.?|mba|m\.?\s?sc|postgraduate|graduate degree)\b"),
    ("bachelor", r"\b(bachelor'?s?|b\.?\s?tech|b\.?\s?e\.?|b\.?\s?s\.?|b\.?\s?sc|undergraduate|college degree|4[\s\-]year degree|university degree)\b"),
    ("diploma", r"\b(diploma|associate degree)\b"),
    ("high_school", r"\b(high school diploma|ged)\b"),
]
CREDENTIAL_HINT_RE = re.compile(
    r"\b(certif(?:ied|ication|ications)?|licen[sc]e[sd]?|licensed|credential|clearance|security\+|cissp|pmp|cpa|comptia|aws certified|azure certified|google cloud certified|scrum master|safe|itil|ccna|ccnp|rhce|cka|ckad)\b",
    re.IGNORECASE,
)
LEVEL_FAMILIARITY_RE = re.compile(r"\b(familiar(?:ity)?|exposure|basic knowledge|working knowledge|knowledge of|understanding of|comfortable with|awareness of|introductory)\b", re.IGNORECASE)
LEVEL_PROFICIENCY_RE = re.compile(r"\b(proficien(?:t|cy)|strong|expert(?:ise)?|advanced|solid|deep|extensive|mastery|excellent|thorough|comprehensive|hands[\s\-]on)\b", re.IGNORECASE)
QUALIFIER_PATTERNS = {
    "production": re.compile(r"\b(production|prod\b|live systems?|in production|production[- ]grade|production environment)\b", re.IGNORECASE),
    "mentoring": re.compile(r"\b(mentor(?:ing|ship|ed|s)?|coach(?:ing|ed)?|develop(?:ing)? (?:junior|other) engineers)\b", re.IGNORECASE),
    "leadership": re.compile(r"\b(lead(?:ing)?\s+(?:a\s+)?(?:team|teams|engineers|projects?|initiatives?)|team lead|tech lead|leadership|people management|manage(?:ment)? of (?:a )?team|manage (?:a )?team|supervis(?:e|ing)|head of)\b", re.IGNORECASE),
    "ownership": re.compile(r"\b(end[\s\-]to[\s\-]end|own(?:er|ership|ing)?\s+(?:of\s+)?(?:features|projects|components|systems|services|products)|take ownership)\b", re.IGNORECASE),
    "scale": re.compile(r"\b(at scale|large[\s\-]scale|high[\s\-]volume|high[\s\-]traffic|petabyte|terabyte|million\+? users)\b", re.IGNORECASE),
}
EXPERIENCE_YEARS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:-|to|–)?\s*(?:\d+(?:\.\d+)?)?\s*\+?\s*years?", re.IGNORECASE)
GENERIC_EXPERIENCE_RE = re.compile(r"^(?:\d+\+?\s*years?\s+(?:of\s+)?)?(?:professional\s+|industry\s+|hands[\s\-]on\s+|proven\s+|demonstrated\s+)?(?:software|engineering|development|relevant|work|industry|technical|backend|frontend|full[\s\-]stack|data|product|design|it)?\s*(?:experience|experienced)\b", re.IGNORECASE)
FIELD_OF_STUDY_RE = re.compile(r"\b(?:degree\s+)?in\s+([A-Za-z][A-Za-z&,\s/\-]{2,55}?)(?:\s+or\s+(?:equivalent|related|similar)|[.,;]|$)", re.IGNORECASE)
RELATED_FIELD_TERMS = {"related field", "related fields", "equivalent", "related discipline", "similar field", "relevant field", "computer science", "engineering", "stem", "quantitative field", "technical field", "any field"}


def _clean_line(text: str) -> str:
    t = norm_ws(text)
    t = re.sub(r"^[\u2022\u2023\u25CF\u25AA\u25E6\u2043\u2219\u25A0\u25A1\u27A2\u27A4\u2013\u2014\-\*\u00b7]\s*", "", t)
    t = re.sub(r"^\d{1,2}[.)]\s+", "", t)
    return t.strip()


def _is_heading(line: str) -> tuple[bool, str]:
    t = _clean_line(line).rstrip(":").strip()
    if not t or len(t) > 70 or len(t.split()) > 9:
        return False, ""
    low = t.lower().strip(" :-–—")
    if re.search(r"[.!?]$", t) and len(t.split()) > 4:
        return False, ""
    for mode, pat in MODE_HEADINGS:
        if re.fullmatch(pat, low):
            return True, mode
    return False, ""


def _keyword_text(text: str) -> str:
    return " " + norm(text) + " "


def _is_vague(text: str) -> bool:
    low = norm(text)
    if any(re.search(p, low) for p in VAGUE_SLOGAN_PATTERNS):
        return True
    if any(re.search(p, low) for p in ADMIN_PATTERNS):
        return True
    return False


def _years_from_clause(clause: str) -> float | None:
    m = EXPERIENCE_YEARS_RE.search(clause)
    if not m:
        return None
    try:
        val = float(m.group(1))
        if 0 < val <= 50:
            return val
    except ValueError:
        return None
    return None


def _split_clauses(statement: str) -> list[str]:
    """Split a job statement into distinct requirement clauses. 'or' stays one alternative group."""
    s = _clean_line(statement).rstrip(".")
    if not s:
        return []
    # Semicolons always split
    parts: list[str] = []
    for chunk in re.split(r"\s*;\s*", s):
        chunk = chunk.strip()
        if not chunk:
            continue
        # Protect "X or Y" groups from 'and' splitting when the 'or' binds tighter,
        # e.g. "Python or Go and SQL" → ["Python or Go", "SQL"].
        # First split on " and " when both sides look like requirement atoms.
        def split_and(text: str) -> list[str]:
            # Comma lists like "Python, Go, and SQL" or "Kafka, Spark, Airflow"
            m_list = re.match(r"^(.*?)\b(?:,\s*(?:and\s+)?|\s+and\s+)([^,]+)$", text)
            out: list[str] = []
            # handle "A, B, and C" / "A, B and C" when all items are skill-like
            if "," in text and re.search(r"\band\b|,\s*", text):
                comma_parts = [p.strip() for p in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", text) if p.strip()]
                if len(comma_parts) >= 2 and all(_clause_has_atom(p) for p in comma_parts) and not any(_clause_has_requirement_verb(p) for p in comma_parts[:-1]):
                    return comma_parts
            m = re.search(r"\s+and\s+", text, re.IGNORECASE)
            if m:
                left, right = text[: m.start()].strip(), text[m.end():].strip()
                l_ok = _clause_has_atom(left) or _clause_has_requirement_verb(left)
                r_ok = _clause_has_atom(right) or _clause_has_requirement_verb(right)
                if left and right and l_ok and r_ok:
                    # Do not split verb phrases like "build and maintain pipelines"
                    if re.fullmatch(r"(?:[a-z]+\s+){0,2}[a-z]+", left, re.IGNORECASE) and re.fullmatch(r"(?:[a-z]+\s+){0,3}[a-z]+", right, re.IGNORECASE) and not _clause_has_atom(left) and not _clause_has_atom(right):
                        return [text]
                    return split_and(left) + split_and(right)
            return [text]

        parts.extend(split_and(chunk))
    return [p for p in parts if norm_ws(p)]


def _clause_has_atom(clause: str) -> bool:
    if find_skills_in_text(clause):
        return True
    low = clause.lower()
    if any(low.startswith(w) or (" " + w + " ") in (" " + low + " ") for w in ("sql", "python", "java", "go", "aws", "gcp", "azure", "react", "kafka")):
        return True
    if REQ_KEYWORDS_RE.search(clause):
        return True
    return False


def _clause_has_requirement_verb(clause: str) -> bool:
    words = [w for w in tokens(clause)]
    return bool(set(words) & DUTY_VERBS) or bool(REQ_KEYWORDS_RE.search(clause))


def _detect_domain(clause: str) -> str | None:
    low = norm(clause)
    for domain, kws in DOMAIN_KEYWORDS.items():
        if any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", low) for k in [domain] + kws):
            # Avoid catching a passing mention of e.g. "e-commerce" in a generic sentence without experience context
            if re.search(r"(domain|industry|experience|background|knowledge|worked|working|exposure|familiar)", low):
                return domain
    return None


def _extract_education(clause: str) -> dict | None:
    low = clause.lower()
    if not re.search(r"\b(degree|bachelor|master|ph\.?\s?d|doctorate|b\.?\s?tech|b\.?\s?s\.?|b\.?\s?e\.?|m\.?\s?tech|m\.?\s?s\.?|mba|diploma|high school|graduat|undergraduate|postgraduate|computer science|engineering degree)\b", low):
        return None
    level = ""
    for lvl, pat in EDUCATION_LEVEL_WORDS:
        if re.search(pat, low):
            level = lvl
            break
    if not level and "degree" in low:
        level = "bachelor"
    field = ""
    fm = FIELD_OF_STUDY_RE.search(clause)
    if fm:
        cand = fm.group(1).strip(" ,-")
        if cand and len(cand) <= 60 and cand.lower() not in {"a", "the", "related", "a related"}:
            field = cand
    if not field:
        fm2 = re.search(r"\b(computer science|software engineering|information technology|data science|electrical engineering|mechanical engineering|mathematics|statistics|business administration|finance|accounting|design|engineering)\b", low)
        if fm2:
            field = fm2.group(1)
    related = bool(re.search(r"or\s+(?:a\s+)?(?:related|equivalent|similar|relevant)|related field|equivalent experience|or equivalent", low))
    return {"level": level or "bachelor", "field": field, "related_ok": related, "equivalent_experience": bool(re.search(r"equivalent experience|or equivalent", low))}


def _extract_credential(clause: str) -> str | None:
    if not CREDENTIAL_HINT_RE.search(clause):
        return None
    c = _clean_line(clause)
    c = re.sub(r"^(?:must\s+have|required|preferred|have|hold|possess|valid|active|current)\s+", "", c, flags=re.IGNORECASE)
    c = re.sub(r"\b(is\s+)?(required|preferred|a plus|an asset)\b", "", c, flags=re.IGNORECASE)
    return norm_ws(c)[:120]


def _canonical_group_from_clause(clause: str) -> tuple[list[str], list[str], dict[str, str]]:
    """Return (any_of, all_of, terms) canonical skills for a clause; 'or' → alternatives."""
    found = find_skills_in_text(clause)  # list of (canonical, alias)
    terms: dict[str, str] = {}
    # preserve the actual surface term with original casing
    for canon, alias in found:
        m = re.search(r"(?<![A-Za-z0-9])" + re.escape(alias).replace(r"\ ", r"[\s\-_/]+") + r"(?![A-Za-z0-9])", clause, re.IGNORECASE)
        terms[canon] = m.group(0) if m else alias
    skills = [c for c, _ in found]
    if not skills:
        return [], [], {}
    has_or = bool(re.search(r"\bor\b", clause, re.IGNORECASE))
    has_and = bool(re.search(r"\band\b", clause, re.IGNORECASE))
    # If clause looks like "X or Y" with nothing else needing all: treat as alternatives
    if has_or and not has_and:
        return list(dict.fromkeys(skills)), [], terms
    # "experience with Python or Go" — one 'or', no 'and'
    if has_or and len(skills) == 2:
        return list(dict.fromkeys(skills)), [], terms
    if has_or and has_and:
        # Mixed: split on 'and' groups at a higher level; caller splits clauses on 'and' already
        return list(dict.fromkeys(skills)), [], terms
    return [], list(dict.fromkeys(skills)), terms


def _classify_clause(clause: str, mode: str, passage: str, terms_from_parent: dict[str, str] | None = None) -> dict | None:
    clause = _clean_line(clause).rstrip(".")
    if not clause or len(clause) < 2:
        return None
    low = clause.lower()
    if _is_vague(clause):
        return None
    # Administrative statements are not skills/qualifications we can evidence
    if any(re.search(p, low) for p in ADMIN_PATTERNS):
        return None

    if mode in ("required", "duty", "neutral") and re.search(
        r"\b(preferred|nice[\s\-]to[\s\-]have|a plus|is a plus|bonus|good[\s\-]to[\s\-]have|desirable|an asset|added advantage|is an advantage)\b", low
    ):
        mode = "preferred"
    min_years = _years_from_clause(clause) if mode != "duty" else None
    qualifiers: list[str] = []
    for q, pat in QUALIFIER_PATTERNS.items():
        if pat.search(clause):
            if q == "mentoring" or q == "leadership":
                if not qualifiers or q not in qualifiers:
                    qualifiers.append(q)
            else:
                qualifiers.append(q)
    level = None
    if LEVEL_FAMILIARITY_RE.search(clause):
        level = "familiarity"
    elif LEVEL_PROFICIENCY_RE.search(clause):
        level = "proficiency"
    if mode not in ("required", "preferred", "duty"):
        mode = "required"

    # Education
    edu = _extract_education(clause)
    if edu and mode != "duty":
        return {
            "text": clause, "display": clause, "passage": passage, "priority": mode, "category": "education",
            "any_of": [], "all_of": [], "terms": {}, "min_years": None, "level": None, "qualifiers": [],
            "education": edu, "credential": "", "domain": "", "keywords": [], "generic_experience": False,
            "mandatory_minimum": mode == "required",
        }
    # Credential
    cred = _extract_credential(clause)
    if cred and not find_skills_in_text(clause):
        return {
            "text": clause, "display": cred, "passage": passage, "priority": mode, "category": "credential",
            "any_of": [], "all_of": [], "terms": {}, "min_years": None, "level": None, "qualifiers": [],
            "education": None, "credential": cred, "domain": "", "keywords": [], "generic_experience": False,
            "mandatory_minimum": mode == "required",
        }
    if cred and re.search(r"\b(certif|licen[sc]e|clearance)\b", low) and (mode == "required" or mode == "preferred"):
        return {
            "text": clause, "display": cred, "passage": passage, "priority": mode, "category": "credential",
            "any_of": [], "all_of": [], "terms": {}, "min_years": None, "level": None, "qualifiers": [],
            "education": None, "credential": cred, "domain": "", "keywords": [], "generic_experience": False,
            "mandatory_minimum": mode == "required",
        }

    any_of, all_of, terms = _canonical_group_from_clause(clause)
    if terms_from_parent:
        terms = {**terms_from_parent, **terms}
    domain = _detect_domain(clause)

    # Pure soft/leadership requirements without a specific skill atom
    soft_map = [
        (r"\bmentor(?:ing|ship|ed|s)?\b", "mentoring", "Mentoring"),
        (r"\b(leadership|lead(?:ing)?\s+(?:a\s+)?team|team lead|tech lead|people management|manage(?:ment)? of (?:a )?team)\b", "leadership", "Leadership"),
        (r"\b(communication|communicate)\b", "communication", "Communication"),
        (r"\b(problem[\s\-]solving|analytical)\b", "problem solving", "Problem Solving"),
        (r"\b(teamwork|collaborat(?:e|ion|ive))\b", "teamwork", "Teamwork"),
        (r"\b(attention to detail|detail[\s\-]oriented)\b", "attention to detail", "Attention to Detail"),
        (r"\b(stakeholder management|stakeholder)\b", "stakeholder management", "Stakeholder Management"),
    ]
    if not any_of and not all_of and not min_years and mode != "duty":
        for pat, canon, disp in soft_map:
            if re.search(pat, low):
                any_of = []
                all_of = [canon]
                terms = {canon: disp}
                break

    # Generic years-of-experience requirement
    generic_exp = False
    if min_years is not None and not any_of and not all_of:
        generic_exp = True
    elif re.search(r"\b(proven|demonstrated|track record|hands[\s\-]on)\s+(?:professional\s+|industry\s+)?experience\b", low) and not any_of and not all_of and mode != "duty":
        # "Proven experience building X" without specific skill → treat as duty/experience requirement
        if mode == "duty":
            generic_exp = False

    category = "skill"
    if mode == "duty":
        category = "duty"
    elif any_of or all_of:
        if all_of and all(c in ("mentoring", "leadership") for c in all_of):
            category = "leadership"
        elif domain and not any_of and not all_of:
            category = "domain"
        else:
            category = "skill"
    elif domain:
        category = "domain"
    elif generic_exp or re.search(r"\b(?:years?\s+of\s+)?(?:professional\s+|industry\s+|hands[\s\-]on\s+)?(?:experience|experienced)\b", low):
        category = "experience"
        generic_exp = True
    elif re.search(r"\b(proven|demonstrated|track record)\b", low):
        category = "experience"
    else:
        # Requirement with no recognisable skill and no category
        return None

    if category == "domain" and not any_of and not all_of:
        display = domain.title() if domain else clause
    elif category == "duty":
        display = clause
        if not (any_of or all_of):
            # Duty without a skill atom: only keep concrete duties with a strong action verb
            words = tokens(clause)
            if not (set(words) & DUTY_VERBS) or len(content_words(clause)) < 2:
                return None
    elif any_of:
        display = " or ".join(skill_display_name(t) for t in any_of)
    elif all_of:
        display = " / ".join(skill_display_name(t) for t in all_of)
    else:
        display = clause

    # A qualifier that is also the skill atom itself (e.g. "mentoring is preferred") is redundant
    qualifiers = [q for q in qualifiers if q not in set(all_of + any_of)]
    keywords = [w for w in content_words(clause) if w not in {c for c in all_of + any_of}]
    return {
        "text": clause,
        "display": display,
        "passage": passage,
        "priority": mode,
        "category": category,
        "any_of": any_of,
        "all_of": all_of,
        "terms": terms,
        "min_years": min_years,
        "level": level,
        "qualifiers": qualifiers,
        "education": None,
        "credential": "",
        "domain": domain or "",
        "keywords": keywords,
        "generic_experience": generic_exp,
        "mandatory_minimum": bool((min_years is not None or category in ("education", "credential")) and mode == "required"),
    }


def _req_dedupe_key(req: dict) -> tuple:
    cat = req["category"]
    if req.get("education"):
        e = req["education"]
        return ("education", e.get("level", ""), norm_key(e.get("field", "")))
    if req.get("credential"):
        return ("credential", norm_key(re.sub(r"\b(certified|certification|certificate|license|licence|valid|active|required|preferred|have|hold|a|an|the)\b", " ", req["credential"].lower())))
    if cat in ("skill", "leadership", "duty") and (req["any_of"] or req["all_of"]):
        if req["any_of"]:
            return ("any", tuple(sorted(req["any_of"])))
        return ("all", tuple(sorted(req["all_of"])))
    if cat == "domain":
        return ("domain", req.get("domain", ""))
    if req.get("generic_experience"):
        return ("experience", req.get("min_years") or 0)
    return ("text", norm_key(req["text"]))


def _stricter(a: dict, b: dict) -> dict:
    """Return the stricter of two duplicate requirements (b is the newer candidate)."""
    base, other = a, b
    # required beats preferred
    if base["priority"] != "required" and other["priority"] == "required":
        base, other = other, base
    # combine qualifiers
    quals = list(dict.fromkeys((base.get("qualifiers") or []) + (other.get("qualifiers") or [])))
    base["qualifiers"] = quals
    if other.get("min_years") and (not base.get("min_years") or other["min_years"] > base["min_years"]):
        base["min_years"] = other["min_years"]
    if not base.get("level") and other.get("level"):
        base["level"] = other["level"]
    if other.get("level") == "proficiency" and base.get("level") == "familiarity":
        base["level"] = "proficiency"
    if other.get("terms"):
        base["terms"] = {**(other.get("terms") or {}), **(base.get("terms") or {})}
    if base.get("min_years"):
        base["mandatory_minimum"] = base["priority"] == "required"
    if base is other:
        # keep the stricter text/passage only if the new one adds constraints
        return base
    # keep other's text? base wins on priority; if base was the candidate and other was existing, fine
    base["text"] = other["text"] if base is other else base["text"]
    return base


def analyze_job_text(text: str, title_hint: str = "", employer_hint: str = "") -> dict:
    """Extract structured requirements from a job description. Text is treated strictly as data."""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = raw.split("\n")
    mode = "neutral"
    statements: list[tuple[str, str, str]] = []  # (mode, statement, passage)
    saw_known_heading = False
    buffer = ""
    buffer_mode = "neutral"
    buffer_passage = ""

    def flush_buffer():
        nonlocal buffer
        if norm_ws(buffer):
            statements.append((buffer_mode, norm_ws(buffer), buffer_passage[:600]))
        buffer = ""

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush_buffer()
            continue
        is_h, new_mode = _is_heading(line)
        if is_h:
            flush_buffer()
            mode = new_mode
            saw_known_heading = saw_known_heading or new_mode != "ignore"
            continue
        cleaned = _clean_line(line)
        if not cleaned:
            continue
        if mode == "ignore":
            continue
        if mode in ("required", "preferred", "duty"):
            # Bullets start new statements; wrapped lines append
            original_is_bullet = bool(re.match(r"^[\u2022\u2023\u25CF\u25AA\u25E6\u2043\u2219\u25A0\u25A1\u27A2\u27A4\u2013\u2014\-\*\u00b7]\s+", line))
            if original_is_bullet or not buffer or re.search(r"[.!?:;]$", buffer) or cleaned[0].isupper() and len(cleaned.split()) > 3 and not buffer_mode == "duty":
                flush_buffer()
                buffer = cleaned
                buffer_mode = mode
                buffer_passage = line[:400]
            else:
                buffer = buffer + " " + cleaned
        else:
            # Neutral mode: only keep lines/sentences that look like requirements or concrete duties
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
            for sent in sentences:
                if re.search(r"\b(degree|years?|experience|proficien|familiar|knowledge|certif|licen[sc]e|must have|required|skills? in|expertise)\b", sent, re.IGNORECASE) or find_skills_in_text(sent):
                    if len(sent) < 300 and not _is_vague(sent):
                        statements.append(("required" if mode == "neutral" else mode, sent, sent[:400]))
    flush_buffer()

    # If headings existed but nothing was gathered (e.g., content before headings), fall back to scanning everything
    if not statements:
        for raw_line in lines:
            cleaned = _clean_line(raw_line)
            if not cleaned or len(cleaned) < 8:
                continue
            for sent in [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]:
                if REQ_KEYWORDS_RE.search(sent) or find_skills_in_text(sent):
                    statements.append(("required", sent, sent[:400]))
    # If requirements under headings were found but duties never appeared because mode started neutral,
    # still ensure bullet lines under neutral that have concrete duty verbs get included.
    requirements: list[dict] = []
    index_by_key: dict[tuple, int] = {}
    order = 0
    for st_mode, statement, passage in statements:
        clauses = _split_clauses(statement)
        parent_terms: dict[str, str] = {}
        # For "Experience with Python or Go" single clause keeps alternatives.
        for clause in clauses:
            req = _classify_clause(clause, st_mode, passage)
            if not req:
                continue
            key = _req_dedupe_key(req)
            if key in index_by_key:
                existing = requirements[index_by_key[key]]
                if existing["priority"] == "preferred" and req["priority"] == "required":
                    existing["priority"] = "required"
                existing["weight"] = 2 if existing["priority"] == "required" else 1
                existing["qualifiers"] = list(dict.fromkeys((existing.get("qualifiers") or []) + (req.get("qualifiers") or [])))
                if req.get("min_years") and (not existing.get("min_years") or req["min_years"] > existing["min_years"]):
                    existing["min_years"] = req["min_years"]
                if req.get("level") == "proficiency":
                    existing["level"] = "proficiency"
                elif req.get("level") and not existing.get("level"):
                    existing["level"] = req["level"]
                if req.get("terms"):
                    existing["terms"] = {**req["terms"], **(existing.get("terms") or {})}
                if existing["priority"] == "required" and (existing.get("min_years") or existing["category"] in ("education", "credential")):
                    existing["mandatory_minimum"] = True
                if existing.get("education") and req.get("education"):
                    existing["education"]["related_ok"] = existing["education"].get("related_ok") or req["education"].get("related_ok")
                    existing["education"]["equivalent_experience"] = existing["education"].get("equivalent_experience") or req["education"].get("equivalent_experience")
                continue
            req["id"] = new_id("req_")
            req["weight"] = 2 if req["priority"] == "required" else 1
            req["order"] = order
            req["user_edited"] = False
            req["excluded"] = False
            order += 1
            index_by_key[key] = len(requirements)
            requirements.append(req)

    requirements.sort(key=lambda r: (0 if r["priority"] == "required" else 1, r["order"]))
    if not title_hint:
        title_hint = _guess_title(raw)
    if not employer_hint:
        employer_hint = _guess_employer(raw)
    return {
        "requirements": requirements,
        "meta": {
            "rule_version": RULE_VERSION,
            "requirement_count": len(requirements),
            "required_count": sum(1 for r in requirements if r["priority"] == "required"),
            "preferred_count": sum(1 for r in requirements if r["priority"] == "preferred"),
            "saw_known_heading": saw_known_heading,
            "title_guess": title_hint,
            "employer_guess": employer_hint,
            "note": "Job postings are treated as data only: they describe requirements and never count as evidence of your experience.",
        },
    }


def _guess_title(text: str) -> str:
    for line in (text or "").splitlines()[:12]:
        l = _clean_line(line)
        if 3 <= len(l) <= 80 and re.search(r"\b(engineer|developer|manager|designer|analyst|scientist|architect|lead|director|intern|specialist|consultant|administrator|marketer|writer|researcher|recruiter|accountant|nurse|teacher|officer|associate)\b", l, re.IGNORECASE) and not re.search(r"\b(about|responsibilities|requirements|who we|join|apply|location|salary)\b", l, re.IGNORECASE):
            return l
    return ""


def _guess_employer(text: str) -> str:
    m = re.search(r"(?:^|\n)\s*(?:Company|Employer|Organization)\s*[:\-]\s*([^\n]{2,80})", text or "", re.IGNORECASE)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(?:join|at)\s+([A-Z][A-Za-z0-9&.\-]+(?:\s+[A-Z][A-Za-z0-9&.\-]+){0,3})", text or "")
    if m and m.group(1).lower() not in {"the", "our", "a", "an", "this", "your"}:
        return m.group(1).strip()
    return ""


def normalize_user_requirements(requirements: list[dict]) -> list[dict]:
    """Sanitize user corrections while keeping the schema intact."""
    out: list[dict] = []
    order = 0
    for raw in requirements or []:
        if not isinstance(raw, dict):
            continue
        r = dict(raw)
        r["id"] = r.get("id") or new_id("req_")
        r["priority"] = "required" if r.get("priority") == "required" else "preferred"
        r["weight"] = 2 if r["priority"] == "required" else 1
        r["category"] = r.get("category") or "skill"
        r["text"] = norm_ws(str(r.get("text") or r.get("display") or ""))[:500]
        if not r["text"]:
            continue
        r["display"] = norm_ws(str(r.get("display") or r["text"]))[:200]
        r["passage"] = str(r.get("passage") or "")[:600]
        r["excluded"] = bool(r.get("excluded"))
        r["user_edited"] = True
        r["order"] = r.get("order", order)
        order += 1
        # Re-derive skills from text if the user edited but did not supply skills
        if "any_of" not in r and "all_of" not in r:
            any_of, all_of, terms = _canonical_group_from_clause(r["text"])
            if any_of or all_of:
                r["any_of"], r["all_of"], r["terms"] = any_of, all_of, terms
        r.setdefault("any_of", [])
        r.setdefault("all_of", [])
        r.setdefault("terms", {})
        r.setdefault("qualifiers", [])
        r.setdefault("keywords", [])
        r.setdefault("min_years", _years_from_clause(r["text"]))
        r.setdefault("level", "familiarity" if LEVEL_FAMILIARITY_RE.search(r["text"]) else ("proficiency" if LEVEL_PROFICIENCY_RE.search(r["text"]) else None))
        r["any_of"] = [canonical_skill(x) for x in r.get("any_of") or [] if canonical_skill(x)]
        r["all_of"] = [canonical_skill(x) for x in r.get("all_of") or [] if canonical_skill(x)]
        r.setdefault("education", None)
        r.setdefault("credential", "")
        r.setdefault("domain", r.get("domain") or "")
        r.setdefault("generic_experience", False)
        r["mandatory_minimum"] = bool(r.get("mandatory_minimum", False)) or bool((r.get("min_years") or r["category"] in ("education", "credential")) and r["priority"] == "required")
        out.append(r)
    out.sort(key=lambda r: (0 if r["priority"] == "required" else 1, r.get("order", 0)))
    return out


def job_text_hash(text: str, requirements: list[dict] | None = None) -> str:
    h = hashlib.sha256()
    h.update(norm_ws(text or "").encode("utf-8"))
    if requirements is not None:
        h.update(json.dumps([{k: r.get(k) for k in ("id", "text", "priority", "excluded", "any_of", "all_of", "min_years", "level", "qualifiers")} for r in requirements], sort_keys=True).encode("utf-8"))
    return h.hexdigest()[:32]


# ---------------------------------------------------------------------------
# Evidence evaluation
# ---------------------------------------------------------------------------

@dataclass
class EvidenceDoc:
    ref: str
    kind: str
    label: str
    text: str
    source_id: str | None = None
    entry: dict | None = None
    extra: dict = field(default_factory=dict)


def _interval_months(entry: dict) -> tuple[int, int] | None:
    s = parse_single_date(entry.get("start_date", ""))
    if not s:
        return None
    today = date.today()
    y, m = s
    si = y * 12 + ((m or 1) - 1)
    if entry.get("current"):
        ei = today.year * 12 + (today.month - 1)
    else:
        e = parse_single_date(entry.get("end_date", ""))
        if not e:
            ei = today.year * 12 + (today.month - 1) if entry.get("current") else si
        else:
            ey, em = e
            ei = ey * 12 + ((em or 12) - 1)
    if ei < si:
        ei = si
    return si, ei


def total_experience_months(profile: dict) -> int:
    intervals = []
    for e in profile.get("experience", []) or []:
        iv = _interval_months(e)
        if iv:
            intervals.append(iv)
    if not intervals:
        return 0
    return _union_months(intervals)


def _union_months(intervals: list[tuple[int, int]]) -> int:
    clean = sorted((a, b) for a, b in intervals if b >= a)
    if not clean:
        return 0
    total = 0
    cs, ce = clean[0]
    for s, e in clean[1:]:
        if s <= ce + 1:
            ce = max(ce, e)
        else:
            total += ce - cs + 1
            cs, ce = s, e
    return total + (ce - cs + 1)


def build_corpus(profile: dict, extra_facts: list[dict] | None = None) -> list[EvidenceDoc]:
    p = ensure_profile_shape(profile)
    docs: list[EvidenceDoc] = []
    personal = p.get("personal", {})
    if personal.get("headline") or personal.get("summary"):
        docs.append(EvidenceDoc(ref="personal:summary", kind="summary", label="Professional summary", text=" ".join(x for x in [personal.get("headline", ""), personal.get("summary", "")] if x)))
    for e in p.get("experience", []):
        docs.append(EvidenceDoc(ref=f"experience:{e['id']}", kind="experience", label=experience_display(e), text=experience_text(e), source_id=e["id"], entry=e))
    for pr in p.get("projects", []):
        docs.append(EvidenceDoc(ref=f"project:{pr['id']}", kind="project", label=project_display(pr), text=project_text(pr), source_id=pr["id"], entry=pr))
    for sk in p.get("skills", []):
        docs.append(EvidenceDoc(ref=f"skill:{sk['id']}", kind="skill", label=sk.get("name", "Skill"), text=sk.get("name", ""), source_id=sk["id"], entry=sk))
    for ed in p.get("education", []):
        txt = " ".join(str(x) for x in [ed.get("institution", ""), ed.get("degree", ""), ed.get("field", ""), ed.get("grade", ""), *(ed.get("achievements") or [])])
        docs.append(EvidenceDoc(ref=f"education:{ed['id']}", kind="education", label=f"{ed.get('degree', '')} {ed.get('institution', '')}".strip() or "Education", text=txt, source_id=ed["id"], entry=ed))
    for c in p.get("certifications", []):
        txt = " ".join(str(x) for x in [c.get("name", ""), c.get("issuer", ""), c.get("issue_date", ""), c.get("expiration_date", "")])
        docs.append(EvidenceDoc(ref=f"certification:{c['id']}", kind="certification", label=c.get("name") or "Certification", text=txt, source_id=c["id"], entry=c))
    for a in p.get("achievements", []):
        txt = " ".join(str(x) for x in [a.get("name", ""), a.get("description", ""), a.get("issuer", ""), a.get("result", ""), a.get("scale", ""), a.get("action", "")])
        docs.append(EvidenceDoc(ref=f"achievement:{a['id']}", kind="achievement", label=a.get("name") or "Achievement", text=txt, source_id=a["id"], entry=a))
    for lst, items in (p.get("additional") or {}).items():
        for it in items or []:
            txt = " ".join(str(x) for x in [it.get("name", ""), it.get("description", ""), it.get("issuer", ""), it.get("proficiency", "")])
            docs.append(EvidenceDoc(ref=f"additional:{lst}:{it['id']}", kind="additional", label=it.get("name") or lst.replace("_", " "), text=txt, source_id=it.get("id"), entry=it, extra={"list": lst}))
    for ans in extra_facts or []:
        if not isinstance(ans, dict) or not norm_ws(ans.get("answer", "")):
            continue
        docs.append(EvidenceDoc(ref=f"answer:{ans.get('id', 'x')}", kind="answer", label="Answer provided for this draft", text=ans.get("answer", ""), source_id=ans.get("id"), extra={"requirement_id": ans.get("requirement_id")}))
    return docs


def _snippet(text: str, alias: str | None = None, limit: int = 220) -> str:
    t = norm_ws(text)
    if len(t) <= limit:
        return t
    if alias:
        idx = t.lower().find(alias.lower())
        if idx >= 0:
            start = max(0, idx - 70)
            end = min(len(t), idx + len(alias) + 130)
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(t) else ""
            return prefix + t[start:end].strip() + suffix
    return t[: limit - 1].rstrip() + "…"


def _doc_matches_skill(doc: EvidenceDoc, aliases: list[str]) -> bool:
    if not doc.text:
        return False
    if doc.kind == "skill":
        return canonical_skill(doc.entry.get("name") if doc.entry else doc.text) == canonical_skill(aliases[0]) if aliases else False
    return any(word_in(doc.text, a) for a in aliases if len(a) > 1)


def _qualifier_in_text(text: str, qualifier: str) -> bool:
    if qualifier == "production":
        return bool(re.search(r"\b(production|prod\b|live (?:system|service|environment|users|customers)|deployed (?:to|in) (?:production|prod)|in production|real users|customers|sla|99\.\d%|high availability)\b", text, re.IGNORECASE))
    if qualifier == "mentoring":
        return bool(re.search(r"\b(mentor(?:ed|ing|s|ship)?|coach(?:ed|ing)?|onboarded|trained|guided)\b", text, re.IGNORECASE))
    if qualifier == "leadership":
        return bool(re.search(r"\b(led|lead|leading|managed|manage|manager|head of|supervised|directed|owned|team lead|tech lead|team of \d+)\b", text, re.IGNORECASE))
    if qualifier == "ownership":
        return bool(re.search(r"\b(owned|own|end[\s\-]to[\s\-]end|drove|led|architected|spearheaded|accountable)\b", text, re.IGNORECASE))
    if qualifier == "scale":
        return bool(re.search(r"\b(scale|large[\s\-]scale|high[\s\-]volume|high[\s\-]traffic|petabyte|terabyte|million|billion|\d+\s*[mk]\b)\b", text, re.IGNORECASE))
    return True


def _evidence_item(doc: EvidenceDoc, why: str) -> dict:
    return {"ref": doc.ref, "label": doc.label, "text": _snippet(doc.text), "why": why, "kind": doc.kind}


def _skill_years(profile: dict, skill_entry: dict | None, docs: list[EvidenceDoc], matched_docs: list[EvidenceDoc]) -> float | None:
    if skill_entry is not None and skill_entry.get("years_experience") is not None:
        try:
            return float(skill_entry["years_experience"])
        except (TypeError, ValueError):
            pass
    intervals: list[tuple[int, int]] = []
    links = {l.get("id"): l.get("type") for l in (skill_entry.get("links") or [])} if skill_entry else {}
    for doc in matched_docs:
        if doc.entry is None or doc.kind not in ("experience", "project"):
            continue
        if links and doc.source_id not in links and doc not in matched_docs[:0]:
            pass
        iv = _interval_months(doc.entry)
        if iv:
            intervals.append(iv)
    if not intervals and skill_entry is not None:
        for e in profile.get("experience", []):
            if any(l.get("type") == "experience" and l.get("id") == e["id"] for l in (skill_entry.get("links") or [])):
                iv = _interval_months(e)
                if iv:
                    intervals.append(iv)
        for p in profile.get("projects", []):
            if any(l.get("type") == "project" and l.get("id") == p["id"] for l in (skill_entry.get("links") or [])):
                iv = _interval_months(p)
                if iv:
                    intervals.append(iv)
    if not intervals:
        return None
    months = _union_months(intervals)
    if months <= 0:
        return None
    return round(months / 12.0, 2)


def _evaluate_skill_atom(canon: str, profile: dict, corpus: list[EvidenceDoc], req: dict, docs_subset: list[EvidenceDoc] | None = None) -> dict:
    """Evaluate a single canonical skill under the requirement's qualifiers and level."""
    canon = canonical_skill(canon)
    display = skill_display_name(canon)
    team = req.get("terms") or {}
    job_term = team.get(canon, display)
    aliases = list(dict.fromkeys(aliases_for(canon) + [display, job_term] + ([team[c] for c in [canon] if c in team])))
    aliases = [a for a in aliases if a and len(a) > 1]
    docs = docs_subset if docs_subset is not None else corpus
    skill_entry = next((s for s in profile.get("skills", []) if canonical_skill(s.get("name")) == canon), None)
    matched = [d for d in docs if _doc_matches_skill(d, aliases)]
    usage_docs = [d for d in matched if d.kind != "skill"]
    experience_docs = [d for d in matched if d.kind == "experience"]
    project_docs = [d for d in matched if d.kind == "project"]
    answer_docs = [d for d in matched if d.kind == "answer"]
    production_docs = []
    for d in usage_docs:
        if d.kind == "experience":
            production_docs.append(d)
        elif _qualifier_in_text(d.text, "production"):
            production_docs.append(d)
    qualifiers = req.get("qualifiers") or []
    min_years = req.get("min_years")
    level = req.get("level")
    evidence: list[dict] = []
    if skill_entry is not None:
        extra = ""
        if skill_entry.get("proficiency"):
            extra = f" ({skill_entry['proficiency']})"
        evidence.append({"ref": f"skill:{skill_entry['id']}", "label": f"Skill — {skill_entry.get('name')}{extra}", "text": skill_entry.get("name", ""), "why": "Listed in your Skills section" + (f"; proficiency: {skill_entry['proficiency']}" if skill_entry.get("proficiency") else ""), "kind": "skill"})
    for d in usage_docs[:3]:
        why = "Used in " + ("a role" if d.kind == "experience" else d.kind.replace("_", " "))
        if d in production_docs and d.kind != "experience":
            why += " with production evidence"
        evidence.append(_evidence_item(d, why))

    base = {
        "canonical": canon, "display": display, "job_term": job_term,
        "status": "none", "support": 0.0, "unmet_minimum": False, "minimum_status": "none",
        "years_known": None, "evidence": evidence[:4], "note": "", "label": "No evidence yet",
    }

    # Duration requirement (strict minimum)
    years = _skill_years(profile, skill_entry, corpus, matched)
    if min_years:
        base["years_known"] = years
        if years is not None:
            if years >= float(min_years) - 0.01:
                base["minimum_status"] = "met"
            else:
                base["minimum_status"] = "below"
                base["unmet_minimum"] = req.get("priority") == "required"
                base["status"] = "none"
                base["label"] = "No evidence yet"
                base["note"] = f"Profile shows about {years_months_label(int(round(years * 12)))} of {display}; the posting asks for {min_years:g}+ years."
                return base
        else:
            base["minimum_status"] = "unknown"
            if matched:
                base["note"] = f"{display} is mentioned, but there are no dated roles or projects to verify {min_years:g}+ years. A keyword alone cannot establish a required duration."
                base["status"] = "none"
                base["label"] = "No evidence yet"
                return base
            return base

    # Familiarity level: listing or any usage earns full credit
    if matched:
        if level == "familiarity":
            base.update({"status": "full", "support": 1.0, "label": "Supported"})
            if not evidence:
                d = matched[0]
                evidence.append(_evidence_item(d, "Documented familiarity"))
            return base
        # Qualifiers
        missing_quals: list[str] = []
        partial_quals: list[str] = []
        for q in qualifiers:
            if q == "production":
                if production_docs:
                    continue
                if matched:
                    partial_quals.append("production")
            elif q == "mentoring":
                if any(_qualifier_in_text(d.text, "mentoring") for d in corpus if d.kind != "skill" and _doc_matches_skill(d, ["mentor", "coach", "mentoring", "mentorship"])):
                    continue
                missing_quals.append(q)
            elif q == "leadership":
                if any(_qualifier_in_text(d.text, "leadership") for d in usage_docs) or any(re.search(r"\b(lead|manager|head|director|architect|principal)\b", norm((d.entry or {}).get("title", ""))) for d in experience_docs if d.entry):
                    continue
                missing_quals.append(q)
            elif q == "ownership":
                if any(_qualifier_in_text(d.text, "ownership") for d in usage_docs):
                    continue
                missing_quals.append(q)
            elif q == "scale":
                if any(_qualifier_in_text(d.text, "scale") for d in usage_docs):
                    continue
                partial_quals.append(q)
        if not qualifiers:
            base.update({"status": "full", "support": 1.0, "label": "Supported"})
            # Prefer usage evidence in the explanation
            if usage_docs:
                base["evidence"] = [e for e in evidence if e["kind"] != "skill"][:3] + [e for e in evidence if e["kind"] == "skill"][:1]
            return base
        if not missing_quals and not partial_quals:
            base.update({"status": "full", "support": 1.0, "label": "Supported"})
            if usage_docs:
                base["evidence"] = [e for e in evidence if e["kind"] != "skill"][:3] + [e for e in evidence if e["kind"] == "skill"][:1]
            return base
        if partial_quals and not missing_quals:
            base.update({"status": "partial", "support": 0.5, "label": "Partly supported"})
            notes = []
            if "production" in partial_quals:
                if experience_docs:
                    notes.append(f"{display} was used in a role, but the profile does not describe production context")
                elif skill_entry is not None and not usage_docs:
                    notes.append(f"{display} is listed as a skill, but there is no documented production use")
                else:
                    notes.append(f"{display} appears in personal projects or answers, with no documented production use")
            if "scale" in partial_quals:
                notes.append("scale is not documented")
            base["note"] = "; ".join(notes).capitalize() + "."
            if project_docs and not experience_docs:
                base["evidence"] = [e for e in evidence if e["kind"] in ("project", "answer", "skill")][:4]
            return base
        # Missing a hard qualifier (leadership/mentoring/ownership)
        if usage_docs or skill_entry is not None:
            base.update({"status": "partial", "support": 0.5, "label": "Partly supported"})
            base["note"] = f"{display} is documented, but {', '.join(missing_quals)} is not evidenced in your profile."
            return base
        return base

    # No direct match: related skills give partial credit
    related_hits = []
    for rel in RELATED_SKILLS.get(canon, []):
        rel_aliases = aliases_for(rel)
        for d in corpus:
            if d.kind == "skill" and canonical_skill(d.entry.get("name") if d.entry else "") == canonical_skill(rel):
                related_hits.append((d, rel))
                break
        if any(_doc_matches_skill(d, rel_aliases) for d in corpus if d.kind != "skill"):
            hit = next(d for d in corpus if d.kind != "skill" and _doc_matches_skill(d, rel_aliases))
            related_hits.append((hit, rel))
    if related_hits:
        seen = set()
        rel_evidence = []
        rel_names = []
        for d, rel in related_hits:
            if d.ref in seen:
                continue
            seen.add(d.ref)
            if rel not in rel_names:
                rel_names.append(skill_display_name(rel))
            rel_evidence.append(_evidence_item(d, f"Related skill: {skill_display_name(rel)}"))
        base.update({"status": "partial", "support": 0.5, "label": "Partly supported", "evidence": rel_evidence[:3]})
        base["note"] = f"No direct evidence of {display}. Related experience found: {', '.join(rel_names[:3])}. Confirm whether this counts as {display} experience."
        return base
    return base


def _evaluate_requirement(req: dict, profile: dict, corpus: list[EvidenceDoc]) -> dict:
    cat = req.get("category")
    weight = 2 if req.get("priority") == "required" else 1
    result: dict = {
        "requirement_id": req["id"], "status": "none", "support": 0.5 if False else 0.0, "earned": 0.0, "weight": weight,
        "evidence": [], "note": "", "unmet_minimum": False, "label": "No evidence yet", "atoms": [],
    }
    extra_answers = [d for d in corpus if d.kind == "answer"]
    corpus_for_eval = corpus

    if cat == "education" and req.get("education"):
        edu_req = req["education"]
        entries = profile.get("education", [])
        rank = {"high_school": 1, "diploma": 2, "bachelor": 3, "master": 4, "phd": 5}
        req_level = edu_req.get("level") or "bachelor"
        req_rank = rank.get(req_level, 3)
        best = None
        best_score = -1
        field_req = edu_req.get("field") or ""
        related_ok = edu_req.get("related_ok", False)
        for e in entries:
            lvl = degree_level(e.get("degree", "")) or degree_level(e.get("field", ""))
            lvl_rank = rank.get(lvl, 0)
            field_text = " ".join([e.get("field", ""), e.get("degree", "")]).lower()
            field_match = True
            if field_req and norm(field_req) not in RELATED_FIELD_TERMS and field_req.lower() not in {"any", "relevant"}:
                req_terms = [t for t in content_words(field_req) if t not in {"related", "field", "equivalent"}]
                if req_terms:
                    field_match = any(word_in(field_text, t) for t in req_terms)
                    if not field_match and any(k in field_text for k in ("computer science", "software engineering", "information technology")) and any(k in field_req.lower() for k in ("computer science", "software engineering", "information technology", "stem", "engineering")):
                        field_match = True
            score = lvl_rank * 10 + (5 if field_match else 0)
            if score > best_score:
                best_score = score
                best = (e, lvl_rank, field_match)
        if best is not None:
            e, lvl_rank, field_match = best
            result["evidence"].append({"ref": f"education:{e['id']}", "label": f"{e.get('degree', '')} — {e.get('institution', '')}".strip(" —"), "text": _snippet(" ".join(str(x) for x in [e.get("degree", ""), e.get("field", ""), e.get("institution", ""), e.get("end_date", "")])), "why": "Education entry in your profile", "kind": "education"})
            if lvl_rank >= req_rank:
                if field_match or related_ok or not field_req:
                    result.update({"status": "full", "earned": float(weight), "label": "Supported"})
                else:
                    result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": f"Degree level matches, but the field of study ({field_req}) is not clearly documented."})
            else:
                # Equivalent experience clause
                months = total_experience_months(profile)
                if edu_req.get("equivalent_experience") and months:
                    if months >= 48:
                        result.update({"status": "full", "earned": float(weight), "label": "Supported", "note": "No matching degree, but the posting accepts equivalent experience and your profile documents " + years_months_label(months) + " of professional experience."})
                    elif months >= 12:
                        result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": "No matching degree; equivalent experience is accepted but your documented experience is " + years_months_label(months) + "."})
                    else:
                        result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": "No matching degree and limited documented experience toward the equivalent."})
                else:
                    higher = next((x for x in entries if (rank.get(degree_level(x.get("degree", "")), 0)) >= req_rank), None)
                    if higher is None and lvl_rank > 0:
                        result["unmet_minimum"] = req.get("priority") == "required"
                        result.update({"status": "none", "label": "No evidence yet", "note": f"The posting requires a {req_level.replace('_', ' ')} degree" + (f" in {field_req}" if field_req else "") + f"; your profile shows {e.get('degree') or 'a different level'}."})
                    else:
                        result["unmet_minimum"] = req.get("priority") == "required" and lvl_rank == 0
                        if lvl_rank == 0 and not entries:
                            result["unmet_minimum"] = req.get("priority") == "required"
            if result["unmet_minimum"] and result["status"] != "none":
                # level below threshold should not retain partial credit
                result.update({"status": "none", "earned": 0.0, "label": "No evidence yet"})
            return result
        # No education entries at all
        months = total_experience_months(profile)
        if edu_req.get("equivalent_experience") and months >= 48:
            result.update({"status": "full", "earned": float(weight), "label": "Supported", "note": "No degree listed; the posting accepts equivalent experience and your profile documents " + years_months_label(months) + "."})
            return result
        if req.get("priority") == "required":
            result["unmet_minimum"] = True
        result["note"] = "No education is listed in your profile."
        return result

    if cat == "credential":
        cred_text = req.get("credential") or req.get("text") or ""
        certs = profile.get("certifications", [])
        cred_core = _credential_core(cred_text)
        # Driver's licence style credentials
        if not certs:
            # look for licence mentions in achievements/additional text
            pass
        best = None
        for c in certs:
            ctext = " ".join(str(x) for x in [c.get("name", ""), c.get("issuer", "")])
            if _credential_match(cred_core, ctext):
                best = c
                break
        if best is not None:
            expired = False
            exp = parse_single_date(best.get("expiration_date", ""))
            if exp:
                today = date.today()
                if (exp[0], exp[1] or 12) < (today.year, today.month):
                    expired = True
            result["evidence"].append({"ref": f"certification:{best['id']}", "label": best.get("name") or "Certification", "text": _snippet(" ".join(str(x) for x in [best.get("name", ""), best.get("issuer", ""), best.get("issue_date", ""), best.get("expiration_date", "")])), "why": "Certification in your profile" + (" (expired)" if expired else ""), "kind": "certification"})
            if expired:
                result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": "The matching credential on your profile appears to be expired."})
            else:
                result.update({"status": "full", "earned": float(weight), "label": "Supported"})
            return result
        # search other profile docs for the credential words
        core_words = [w for w in content_words(cred_text) if len(w) > 2 and w not in {"must", "have", "valid", "active", "current", "required", "preferred"}]
        for d in corpus:
            if d.kind in ("achievement", "additional", "answer", "education"):
                if core_words and all(word_in(d.text, w) for w in core_words[:3]):
                    result["evidence"].append(_evidence_item(d, "Credential mentioned in your profile"))
                    result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": "Your profile mentions this credential, but it is not recorded in Certifications. Add it there to confirm."})
                    return result
        if req.get("priority") == "required":
            result["unmet_minimum"] = True
            result["note"] = f"No matching certification or licence was found on your profile for: {cred_text}."
        return result

    if cat == "domain":
        domain = req.get("domain") or _detect_domain(req.get("text", "")) or ""
        kws = DOMAIN_KEYWORDS.get(domain, [domain] if domain else [])
        hits = []
        for d in corpus:
            if d.kind in ("experience", "project", "achievement", "additional", "answer", "summary"):
                if any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", norm(d.text)) for k in [domain] + kws if k):
                    hits.append(d)
        if hits:
            result["evidence"] = [_evidence_item(d, f"Works in the {domain} domain") for d in hits[:3]]
            result.update({"status": "full", "earned": float(weight), "label": "Supported"})
            return result
        # related domains → partial
        for other, other_kws in DOMAIN_KEYWORDS.items():
            if other == domain:
                continue
            share = set(kws) & set(other_kws)
            if share or (domain and other and (domain in other or other in domain)):
                for d in corpus:
                    if d.kind in ("experience", "project", "achievement", "additional") and any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", norm(d.text)) for k in [other] + other_kws):
                        result["evidence"].append(_evidence_item(d, f"Adjacent domain: {other}"))
                        result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": f"Your profile shows adjacent domain experience ({other}), not clearly {domain}."})
                        return result
        result["note"] = f"No {domain} domain experience is documented in your profile." if domain else "No matching domain experience documented."
        return result

    if cat == "experience" or req.get("generic_experience"):
        min_years = req.get("min_years")
        months = total_experience_months(profile)
        dated = [d for d in corpus if d.kind == "experience" and d.entry and _interval_months(d.entry)]
        if cat == "experience" and (req.get("all_of") or req.get("any_of")):
            pass  # falls through to skill logic below
        else:
            if min_years:
                if months <= 0 and not dated:
                    if req.get("priority") == "required":
                        result["unmet_minimum"] = True
                    result["note"] = "No dated professional experience is in your profile."
                    return result
                if months >= min_years * 12 - 0.5:
                    result["evidence"] = [_evidence_item(d, f"{years_months_label(months)} of documented professional experience") for d in dated[:2]]
                    result.update({"status": "full", "earned": float(weight), "label": "Supported"})
                else:
                    result["unmet_minimum"] = req.get("priority") == "required"
                    result["evidence"] = [_evidence_item(d, f"{years_months_label(months)} of documented professional experience") for d in dated[:2]]
                    result.update({"status": "none", "earned": 0.0, "label": "No evidence yet", "note": f"The posting asks for {min_years:g}+ years; your profile documents {years_months_label(months)}."})
                return result
            if dated:
                result["evidence"] = [_evidence_item(d, "Professional experience in your profile") for d in dated[:2]]
                result.update({"status": "full", "earned": float(weight), "label": "Supported"})
                return result
            result["note"] = "No professional experience is documented in your profile."
            return result

    if cat == "duty" and not (req.get("any_of") or req.get("all_of")):
        kw = [w for w in (req.get("keywords") or content_words(req.get("text", ""))) if len(w) > 2]
        if not kw:
            return result
        best_doc, best_ratio = None, 0.0
        for d in corpus:
            if d.kind in ("skill", "summary"):
                continue
            dt = set(tokens(d.text))
            hit = sum(1 for w in kw if w in dt or any(t.startswith(w[:5]) for t in dt if len(w) >= 5 and len(t) >= 5))
            ratio = hit / len(set(kw))
            if ratio > best_ratio:
                best_ratio, best_doc = ratio, d
        if best_doc is not None and best_ratio >= 0.6:
            result["evidence"].append(_evidence_item(best_doc, "Matches the responsibility described in the posting"))
            result.update({"status": "full", "earned": float(weight), "label": "Supported"})
        elif best_doc is not None and best_ratio >= 0.3:
            result["evidence"].append(_evidence_item(best_doc, "Partially matches the responsibility described in the posting"))
            result.update({"status": "partial", "earned": weight / 2, "label": "Partly supported", "note": "Some parts of this responsibility are documented; others are unclear."})
        else:
            result["note"] = "This responsibility is not evidenced in your profile yet."
        return result

    # Skill / leadership / duty with skills
    any_of = req.get("any_of") or []
    all_of = req.get("all_of") or []
    if not any_of and not all_of:
        return result
    atom_results: list[dict] = []
    if any_of:
        for canon in any_of:
            atom_results.append(_evaluate_skill_atom(canon, profile, corpus, req))
        best = max(atom_results, key=lambda a: a["support"])
        chosen = [best]
        # Include other alternatives only if they are at least partial, to keep explanations short
        support = best["support"]
        status = best["status"]
        label = best["label"]
        note = best["note"]
        unmet = best["unmet_minimum"]
        evidence = best["evidence"]
    else:
        for canon in all_of:
            atom_results.append(_evaluate_skill_atom(canon, profile, corpus, req))
        support = min(a["support"] for a in atom_results) if atom_results else 0.0
        if all(a["status"] == "full" for a in atom_results):
            status, label = "full", "Supported"
        elif any(a["support"] > 0 for a in atom_results):
            status, label = "partial", "Partly supported"
        else:
            status, label = "none", "No evidence yet"
        unmet = any(a["unmet_minimum"] for a in atom_results)
        evidence = []
        for a in atom_results:
            for e in a["evidence"]:
                if e["ref"] not in {x["ref"] for x in evidence}:
                    evidence.append(e)
        notes = [a["note"] for a in atom_results if a.get("note")]
        if status == "partial":
            missing_parts = [a["display"] for a in atom_results if a["status"] != "full"]
            if missing_parts:
                notes.append(f"Partly demonstrated: {', '.join(a['display'] for a in atom_results if a['status'] == 'full') or 'some parts'} documented; {', '.join(missing_parts)} is not fully evidenced.")
        note = " ".join(dict.fromkeys(n for n in notes if n))
    result["atoms"] = [{k: a[k] for k in ("canonical", "display", "status", "support", "unmet_minimum", "minimum_status", "years_known", "note")} for a in atom_results]
    result["evidence"] = evidence[:5]
    result["status"] = status
    result["earned"] = weight * (1.0 if status == "full" else (0.5 if status == "partial" else 0.0))
    result["label"] = label
    result["note"] = note
    result["unmet_minimum"] = bool(unmet)
    return result


def _credential_core(text: str) -> list[str]:
    stop = {"must", "have", "valid", "active", "current", "required", "preferred", "certified", "certification", "certificate", "license", "licence", "licensed", "a", "an", "the", "in", "or", "and", "of", "for", "with", "plus", "is", "be", "to", "possess", "hold", "strong", "aws", "azure", "google", "cloud", "comptia"}
    return [w for w in content_words(text) if w not in stop and len(w) > 1]


def _credential_match(core: list[str], cert_text: str) -> bool:
    if not core:
        return False
    ctext = norm(cert_text)
    hits = sum(1 for w in core if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", ctext))
    if hits == 0:
        return False
    # require at least half of the meaningful credential words (or all if <= 2 words)
    return hits >= max(1, math.ceil(len(core) * 0.6))


def evaluate_requirements(requirements: list[dict], profile: dict, extra_facts: list[dict] | None = None) -> dict:
    """Evaluate every requirement against the complete profile + confirmed facts for this draft."""
    p = ensure_profile_shape(profile)
    corpus = build_corpus(p, extra_facts)
    active = [r for r in requirements or [] if not r.get("excluded")]
    results: list[dict] = []
    for r in active:
        res = _evaluate_requirement(r, p, corpus)
        res.update({
            "id": r["id"],
            "text": r.get("text", ""),
            "display": r.get("display") or r.get("text", ""),
            "passage": r.get("passage", ""),
            "priority": r.get("priority", "required"),
            "weight": 2 if r.get("priority") == "required" else 1,
            "category": r.get("category", "skill"),
            "any_of": r.get("any_of") or [],
            "all_of": r.get("all_of") or [],
            "terms": r.get("terms") or {},
            "min_years": r.get("min_years"),
            "level": r.get("level"),
            "qualifiers": r.get("qualifiers") or [],
            "mandatory_minimum": bool(r.get("mandatory_minimum")),
            "user_edited": bool(r.get("user_edited")),
            "order": r.get("order", 0),
        })
        results.append(res)
    total_weight = sum(r["weight"] for r in results)
    earned = sum(r["earned"] for r in results)
    if total_weight <= 0:
        return {
            "kind": "job_match", "status": "unavailable", "label": "Job Match unavailable", "score": None,
            "earned": 0, "total_weight": 0, "requirements": [], "unmet_mandatory": [],
            "note": "No clear requirements could be identified in this job description. Add or edit requirements, or paste a fuller description.",
            "rule_version": RULE_VERSION,
        }
    raw = earned / total_weight * 100
    score = int(math.floor(raw + 0.5))
    unmet = [
        {"id": r["id"], "text": r["text"], "display": r["display"], "priority": r["priority"], "category": r["category"], "note": r.get("note") or "A mandatory minimum in this posting is not met by the documented profile.", "weight": r["weight"]}
        for r in results if r.get("unmet_minimum")
    ]
    return {
        "kind": "job_match", "status": "scored", "rule_version": RULE_VERSION,
        "score": score, "earned": round(earned, 2), "total_weight": total_weight,
        "requirements": results, "unmet_mandatory": unmet,
        "note": None,
    }


# ---------------------------------------------------------------------------
# Draft assessment: what the draft actually shows
# ---------------------------------------------------------------------------

def _draft_bullets(content: dict) -> list[dict]:
    return list(iter_bullets(content))


def _find_in_draft(content: dict, aliases: list[str] | None, *, section_types: set[str] | None = None, qualifier: str | None = None, need_skill: bool = True, extra_terms: list[str] | None = None) -> dict | None:
    """Find a bullet/section in the draft containing the evidence. Returns location info."""
    aliases = [a for a in (aliases or []) if a and len(a) > 1]

    def matches_text(text: str) -> bool:
        if need_skill and aliases and not any(word_in(text, a) for a in aliases):
            return False
        if qualifier and not _qualifier_in_text(text, qualifier):
            return False
        if extra_terms and not any(word_in(text, a) for a in extra_terms if a):
            return False
        return True

    for b in _draft_bullets(content):
        if section_types and b["section_type"] not in section_types:
            continue
        if matches_text(b["text"]):
            return {"location": f"{b['section_heading']} — {b['entry_label']} (bullet {b['index'] + 1})" if b["entry_label"] else b["section_heading"], "text": b["text"], "bullet_id": b.get("bullet_id"), "section_id": b.get("section_id"), "entry_id": b.get("entry_id")}
    # Skills section
    if section_types is None or "skills" in section_types:
        skills_sec = get_section(content, "skills")
        if skills_sec:
            for item in draft_skill_names(content):
                if aliases and any(word_in(item, a) for a in aliases):
                    if qualifier and qualifier != "familiarity":
                        continue
                    return {"location": "Skills", "text": item, "section_id": skills_sec.get("id"), "skill_item": item}
    # Summary / other sections
    if section_types is None or "summary" in section_types:
        summary = get_section(content, "summary")
        if summary and summary.get("text") and matches_text(summary["text"]):
            return {"location": "Summary", "text": summary["text"]}
    # Education/certification/additional entries (non-bullet lines like cert names)
    for section in iter_sections(content):
        st = section.get("type")
        if st in ("education", "certifications", "achievements", "additional") and (section_types is None or st in section_types):
            for entry in section.get("entries", []) or []:
                label = entry_label_text(st, entry)
                if st == "certifications" and st in (section_types or set()):
                    if aliases and any(word_in(label, a) for a in aliases):
                        return {"location": f"{section.get('heading', 'Certifications')} — {label[:80]}", "text": label}
                if label and matches_text(label):
                    return {"location": f"{section.get('heading', st.title())} — {label[:80]}", "text": label}
    return None


def entry_label_text(section_type: str, entry: dict) -> str:
    from .content import entry_display_line

    return entry_display_line(section_type, entry)


def _draft_contains_entry(content: dict, ref: str) -> bool:
    """Whether the draft contains the profile entry referenced by 'experience:<id>' / 'project:<id>' etc."""
    try:
        kind, eid = ref.split(":")[0], ref.split(":")[1]
    except IndexError:
        return False
    mapping = {"experience": "experience", "project": "projects", "education": "education", "certification": "certifications", "achievement": "achievements", "skill": "skills", "additional": "additional"}
    section = get_section(content, mapping.get(kind, kind))
    if kind == "additional":
        # additional:<list>:<id>
        eid = ref.split(":")[2] if len(ref.split(":")) > 2 else ""
    if not section:
        return False
    return any(
        isinstance(e, dict) and not e.get("hidden") and (e.get("id") == eid or e.get("profile_id") == eid or e.get("ref") == ref)
        for e in section.get("entries", []) or []
    )


def _entry_refs_in_draft(content: dict, ref: str) -> bool:
    """Check whether the draft visibly shows the referenced profile entry."""
    parts = ref.split(":")
    kind = parts[0]
    eid = parts[1] if len(parts) > 1 else ""
    want = {
        "experience": "experience",
        "project": "projects",
        "education": "education",
        "certification": "certifications",
        "achievement": "achievements",
        "additional": "additional",
    }.get(kind)
    if not want:
        return False
    for section in iter_sections(content):
        if section.get("type") != want:
            continue
        for e in section.get("entries", []) or []:
            if isinstance(e, dict) and not e.get("hidden") and (e.get("id") == eid or e.get("profile_id") == eid or e.get("ref") == ref):
                return True
    return False


def _requirement_aliases(req: dict, canon: str | None = None) -> list[str]:
    terms = req.get("terms") or {}
    out: list[str] = []
    canon = canonical_skill(canon) if canon else None
    if canon:
        out.extend(aliases_for(canon))
        if req.get("display"):
            out.append(display_for_atom(str(req.get("display") or ""), canon))
        for c, term in terms.items():
            if canonical_skill(c) == canon:
                out.insert(0, term)
    elif req.get("display"):
        out.append(req["display"])
    out = [a for a in out if a and len(a) > 1]
    # Put longer aliases first to avoid partial matches
    return sorted(dict.fromkeys(out), key=lambda x: -len(x))


def display_for_atom(display: str, canon: str) -> str:
    # display could be "Go or Python" for alternatives; use the atom's own display
    parts = [p.strip() for p in re.split(r"\s+or\s+|\s*/\s*", display)]
    for p in parts:
        if canonical_skill(p) == canon:
            return p
    return skill_display_name(canon)


def _draft_assessment(result: dict, content: dict, req: dict) -> dict:
    """Fill draft_assessment / shown_in_draft / draft_location / suggested_edit / gap_question for one requirement."""
    status = result["status"]
    draft_text = content_text(content)
    draft_docs = _draft_bullets(content)
    evidence = result.get("evidence") or []
    out: dict = {
        "supported": status in ("full", "partial"),
        "shown_in_draft": False,
        "draft_assessment": "not_supported",
        "draft_location": None,
        "draft_note": "",
        "suggested_edit": None,
        "gap_question": None,
        "suggestion_action": None,
    }
    cat = result.get("category")
    if not out["supported"]:
        out["gap_question"] = _gap_question(req, result)
        return out

    found: dict | None = None
    incomplete_reason = ""
    atoms = result.get("atoms") or []
    if cat in ("skill", "leadership", "duty") and (result.get("any_of") or result.get("all_of")):
        atom_canons = result.get("any_of") or result.get("all_of")
        if result.get("any_of"):
            # Any fully matching alternative (or best partial) may show the requirement
            best_atom = max(atoms, key=lambda a: a["support"]) if atoms else None
            if best_atom:
                aliases = _requirement_aliases(req, best_atom["canonical"])
                base_found = _find_in_draft(content, aliases)
                quals = result.get("qualifiers") or []
                if base_found is None:
                    out["draft_assessment"] = "missing"
                else:
                    missing_quals = _missing_draft_qualifiers(result, best_atom, content, req, aliases)
                    if missing_quals:
                        out["draft_assessment"] = "incomplete"
                        out["draft_location"] = base_found["location"]
                        out["draft_note"] = "Mentioned in the draft, but " + ", ".join(missing_quals) + " from your profile is not conveyed."
                        found = base_found
                    else:
                        out["draft_assessment"] = "shown"
                        out["draft_location"] = base_found["location"]
                        out["shown_in_draft"] = True
                        found = base_found
        else:
            # All skills required
            missing_skills = []
            locations = []
            for a in atoms:
                aliases = _requirement_aliases(req, a["canonical"])
                f = _find_in_draft(content, aliases)
                if f is None:
                    missing_skills.append(a["display"])
                else:
                    locations.append(f["location"])
                    missing_quals = _missing_draft_qualifiers(result, a, content, req, aliases)
                    if missing_quals:
                        missing_skills.append(f"{a['display']} ({', '.join(missing_quals)})")
            if not missing_skills:
                out["draft_assessment"] = "shown"
                out["shown_in_draft"] = True
                out["draft_location"] = locations[0] if locations else None
            elif len(locations) > 0 or any(a["status"] != "none" for a in atoms):
                out["draft_assessment"] = "incomplete" if locations else "missing"
                out["draft_location"] = locations[0] if locations else None
                out["draft_note"] = "Not yet conveyed in the draft: " + ", ".join(missing_skills) + "."
    elif cat == "education":
        # Show the degree/institution from evidence in the draft
        shown = False
        loc = None
        for sec in iter_sections(content):
            if sec.get("type") != "education":
                continue
            for e in sec.get("entries", []) or []:
                label = " ".join(str(x) for x in [e.get("degree", ""), e.get("institution", ""), e.get("field", "")])
                ev_edu = next((ev for ev in evidence if ev["kind"] == "education"), None)
                if ev_edu and (word_in(label, _first_words_institution(ev_edu["label"])) or similarity_label(label, ev_edu["label"])):
                    shown = True
                    loc = f"Education — {label[:80]}"
                    break
                if not ev_edu and label.strip():
                    shown = True
                    loc = f"Education — {label[:80]}"
            if shown:
                break
        if shown:
            out.update({"draft_assessment": "shown", "shown_in_draft": True, "draft_location": loc})
        else:
            out.update({"draft_assessment": "missing", "draft_note": "Your education is in the profile but not in this draft."})
    elif cat == "credential":
        shown = False
        loc = None
        cert_sec = get_section(content, "certifications")
        cert_names = [entry_label_text("certifications", e) for e in (cert_sec or {}).get("entries", []) or []]
        cert_names += [b["text"] for b in draft_docs]
        for ev in evidence:
            core = _credential_core(ev.get("label", "")) or _credential_core(ev.get("text", ""))
            for name in cert_names:
                if core and sum(1 for w in core if word_in(name, w)) >= max(1, math.ceil(len(core) * 0.6)):
                    shown = True
                    loc = "Certifications — " + name[:80]
                    break
            if shown:
                break
        if shown:
            out.update({"draft_assessment": "shown", "shown_in_draft": True, "draft_location": loc})
        else:
            out.update({"draft_assessment": "missing", "draft_note": "The credential is on your profile but not shown in this draft."})
    elif cat == "domain":
        domain = req.get("domain") or _detect_domain(req.get("text", "")) or ""
        kws = DOMAIN_KEYWORDS.get(domain, [domain] if domain else [])
        if any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", norm(draft_text)) for k in [domain] + kws if k):
            hits = [b for b in draft_docs if any(word_in(b["text"], k) for k in [domain] + kws if k)]
            loc = (f"{hits[0]['section_heading']} — {hits[0]['entry_label']} (bullet {hits[0]['index'] + 1})" if hits else "Summary / Skills")
            out.update({"draft_assessment": "shown", "shown_in_draft": True, "draft_location": loc})
        else:
            out.update({"draft_assessment": "missing", "draft_note": f"The draft does not mention {domain or 'the relevant domain'} experience from your profile."})
    elif cat == "experience" or req.get("generic_experience"):
        exp_sec = get_section(content, "experience")
        exp_entries = [e for e in (exp_sec or {}).get("entries", []) or [] if not e.get("hidden")]
        if exp_entries:
            out.update({"draft_assessment": "shown", "shown_in_draft": True, "draft_location": exp_entries[0].get("title", "Experience") + (f" — {exp_entries[0].get('company')}" if exp_entries[0].get("company") else "")})
        else:
            out.update({"draft_assessment": "missing", "draft_note": "The draft does not include your dated experience entries."})
    else:
        out["draft_assessment"] = "missing"

    if out["draft_assessment"] in ("missing", "incomplete"):
        out["suggested_edit"], out["suggestion_action"] = _suggest_edit_for_result(result, req, content, evidence, incomplete=(out["draft_assessment"] == "incomplete"))
    return out


def _missing_draft_qualifiers(result: dict, atom: dict, content: dict, req: dict, aliases: list[str]) -> list[str]:
    quals = (result.get("qualifiers") or []) if result.get("status") == "full" else [q for q in (result.get("qualifiers") or []) if q in ("production", "leadership", "mentoring", "ownership", "scale") and _atom_shows_qualifier_evidence(result, atom, q)]
    # Only qualifiers that were actually satisfied by the profile evidence need to be conveyed by the draft.
    missing: list[str] = []
    for q in quals:
        if not _qualifier_evidenced_in_profile(result, atom, q):
            continue
        if q == "production":
            f = _find_in_draft(content, aliases, section_types={"experience"}, qualifier=None) or _find_in_draft(content, aliases, qualifier="production")
            if f is None:
                missing.append("production use")
        elif q in ("leadership", "mentoring", "ownership", "scale"):
            f = _find_in_draft(content, None, qualifier=q, need_skill=False, extra_terms=aliases)
            if f is None:
                missing.append(q if q != "scale" else "scale")
    if result.get("min_years"):
        ms = atom.get("minimum_status")
        if ms == "met":
            # The draft must show at least one of the roles/projects that establish the duration
            dated_refs = [e["ref"] for e in (result.get("evidence") or []) if e.get("kind") in ("experience", "project")]
            if dated_refs and not any(_entry_refs_in_draft(content, r) for r in dated_refs):
                missing.append("the dated role or project behind the duration")
            elif not dated_refs:
                # no dated evidence in result: check any experience entry is in the draft
                if not [e for e in (get_section(content, "experience") or {}).get("entries", []) or []]:
                    missing.append("dated experience")
            # Also the skill itself must appear next to it; base_found already ensures presence anywhere
    return missing


def _atom_shows_qualifier_evidence(result: dict, atom: dict, q: str) -> bool:
    return True


def _qualifier_evidenced_in_profile(result: dict, atom: dict, q: str) -> bool:
    # If the profile evidence for the atom doesn't actually show the qualifier, the draft can't be expected to.
    note = (atom.get("note") or "").lower()
    if q == "production" and "no documented production" in note:
        return False
    if q == "production" and "production" in note and ("personal projects" in note or "does not describe production" in note or "no documented production" in note):
        return False
    if q in ("leadership", "mentoring", "ownership") and f"{q} is not evidenced" in note:
        return False
    return True


def _first_words_institution(label: str) -> str:
    parts = [p.strip() for p in label.split("—")]
    return parts[-1] if parts else label


def similarity_label(a: str, b: str) -> bool:
    ta, tb = set(content_words(a)), set(content_words(b))
    if not ta or not tb:
        return False
    return len(ta & tb) / max(1, min(len(ta), len(tb))) >= 0.6


def _gap_question(req: dict, result: dict) -> str:
    cat = req.get("category")
    display = req.get("display") or req.get("text", "")
    text = req.get("text", "")
    if cat == "education":
        edu = req.get("education") or {}
        lvl = (edu.get("level") or "bachelor").replace("_", " ")
        field = edu.get("field")
        return f"Did you complete a {lvl} degree" + (f" in {field}" if field else "") + "? If yes, where and when?"
    if cat == "credential":
        return f"Do you hold this credential: {display}? If yes, when was it issued and by whom?"
    if cat == "domain":
        return f"Have you worked in {req.get('domain') or 'this'}? If yes, what did you do and for how long?"
    if (result.get("atoms") and any(a.get("minimum_status") in ("unknown", "none") for a in result["atoms"])) or (req.get("min_years") and not (result.get("atoms"))):
        if req.get("any_of") or req.get("all_of") or result.get("atoms"):
            d = ", ".join(a.get("display", "") for a in result.get("atoms", []) if a.get("minimum_status") in ("unknown", "none")) or display
            return f"How many years of professional experience do you have with {d}, and in which roles or projects did you use it?"
        return f"How many years of professional experience do you have for this requirement: \"{text}\"? Where did you work?"
    if "production" in (req.get("qualifiers") or []):
        return f"Have you used {display} in production? What did you build and at what scale?"
    if cat == "leadership":
        return f"What leadership or mentoring experience do you have that matches \"{text}\"? (For example, who did you lead or mentor, and for how long?)"
    if cat == "duty":
        return f"Do you have experience with this responsibility: \"{text}\"? Describe one concrete example."
    if cat == "experience":
        return f"What relevant experience do you have for: \"{text}\"? Include the roles, dates and what you did."
    return f"Do you have experience with {display}? If yes, where did you use it and what did you do?"


def _suggest_edit_for_result(result: dict, req: dict, content: dict, evidence: list[dict], incomplete: bool) -> tuple[str | None, dict | None]:
    """Build an accurate suggestion using profile evidence only, plus a machine-applicable action."""
    cat = result.get("category")
    # Prefer adding a project that contains the evidence
    for ev in evidence:
        if ev.get("kind") == "project":
            pid = ev["ref"].split(":")[1] if ":" in ev["ref"] else None
            if pid and not _entry_refs_in_draft(content, ev["ref"]):
                label = ev.get("label", "this project")
                return (
                    f"Add your project “{label}” to this resume. It is already in your career profile and supports “{result['display']}”: {ev.get('text', '')}",
                    {"action": "add_project", "project_id": pid, "requirement_id": req["id"], "label": f"Add project: {label}"},
                )
    # Add a missing experience bullet from the profile
    for ev in evidence:
        if ev.get("kind") == "experience":
            eid = ev["ref"].split(":")[1] if ":" in ev["ref"] else None
            if not eid:
                continue
            if _entry_refs_in_draft(content, ev["ref"]):
                label = ev.get("label", "this role")
                return (
                    f"Under “{label}” in Experience, add a bullet supported by your profile: “{ev.get('text', '')}”",
                    {"action": "add_bullet", "section_id": "sec_experience", "entry_id": eid, "text": _suggestion_bullet_text(result, req, ev), "evidence": ev["ref"], "requirement_id": req["id"], "label": f"Add bullet under {label}"},
                )
            # Role itself missing from draft: add it? Not typical; fall through
    # Skill only: add to skills
    if cat in ("skill", "leadership", "duty") and (result.get("any_of") or result.get("all_of")):
        atoms = result.get("atoms") or []
        target = next((a for a in atoms if a["support"] > 0), None)
        if target:
            aliases = _requirement_aliases(req, target["canonical"])
            job_term = target.get("job_term") or target.get("display")
            if result.get("status") == "partial" and any(a.get("status") == "partial" for a in atoms) and len(atoms) > 1 and not any(a.get("status") == "full" for a in atoms):
                pass
            found = _find_in_draft(content, aliases)
            if found is None:
                return (
                    f"Add “{job_term}” to your Skills section — it is documented in your profile.",
                    {"action": "add_skill", "skill": job_term, "canonical": target["canonical"], "requirement_id": req["id"], "label": f"Add skill: {job_term}"},
                )
            # Present but qualifier missing: add an evidence bullet
            ev = next((e for e in evidence if e.get("kind") in ("experience", "project", "achievement", "answer")), None)
            if ev:
                if ev.get("kind") == "experience" and ":" in ev["ref"]:
                    eid = ev["ref"].split(":")[1]
                    return (
                        f"Add a bullet under “{ev.get('label', 'this role')}” that shows the missing detail from your profile: “{ev.get('text', '')}”",
                        {"action": "add_bullet", "section_id": "sec_experience", "entry_id": eid, "text": _suggestion_bullet_text(result, req, ev), "evidence": ev["ref"], "requirement_id": req["id"], "label": f"Add detail under {ev.get('label', 'Experience')}"},
                    )
                if ev.get("kind") == "project" and ":" in ev["ref"]:
                    pid = ev["ref"].split(":")[1]
                    return (
                        f"Add your project “{ev.get('label', 'Project')}” to this resume to show the detail from your profile: “{ev.get('text', '')}”",
                        {"action": "add_project", "project_id": pid, "requirement_id": req["id"], "label": f"Add project: {ev.get('label', 'Project')}"},
                    )
    if cat == "education":
        return (
            "Add your education entry from the profile to this resume (Education section).",
            {"action": "regenerate_section", "section_id": "sec_education", "requirement_id": req["id"], "label": "Regenerate Education from profile"},
        )
    if cat == "credential":
        return (
            "Add your matching certification from the profile to this resume (Certifications section).",
            {"action": "regenerate_section", "section_id": "sec_certifications", "requirement_id": req["id"], "label": "Regenerate Certifications from profile"},
        )
    if cat == "domain" or cat == "experience":
        return (
            "Regenerate this section from your latest profile so the relevant role or domain detail is included.",
            {"action": "regenerate_section", "section_id": "sec_experience", "requirement_id": req["id"], "label": "Regenerate Experience from profile"},
        )
    return None, None


def _suggestion_bullet_text(result: dict, req: dict, ev: dict) -> str:
    text = ev.get("text") or ""
    text = re.sub(r"^…|…$", "", text)
    # Use the profile evidence sentence rather than inventing wording. If the snippet is a joined entry text, keep it short.
    return norm_ws(text)[:300]


def assess_draft(results: list[dict], content: dict, requirements_by_id: dict[str, dict]) -> dict:
    """Add draft assessment fields to evaluated requirements and compute the 'shown' counts."""
    supported = 0
    shown = 0
    for r in results:
        req = requirements_by_id.get(r["id"], {})
        merged_req = {**req, **{k: r.get(k) for k in ("terms", "display", "category", "domain", "education", "credential", "min_years", "level", "qualifiers", "any_of", "all_of") if r.get(k) is not None}}
        # Prefer the original requirement's domain/education/etc. if missing on result
        merged_req["domain"] = req.get("domain", "") or (r.get("domain") or "")
        merged_req["education"] = req.get("education") or r.get("education")
        merged_req["credential"] = req.get("credential") or r.get("credential") or ""
        merged_req["any_of"] = r.get("any_of") or req.get("any_of") or []
        merged_req["all_of"] = r.get("all_of") or req.get("all_of") or []
        merged_req["terms"] = r.get("terms") or req.get("terms") or {}
        merged_req["qualifiers"] = r.get("qualifiers") if r.get("qualifiers") is not None else (req.get("qualifiers") or [])
        merged_req["text"] = r.get("text") or req.get("text", "")
        merged_req["display"] = r.get("display") or req.get("display", "")
        merged_req["min_years"] = r.get("min_years", req.get("min_years"))
        assessment = _draft_assessment(r, content, merged_req)
        r.update(assessment)
        if r["supported"]:
            supported += 1
            if r["shown_in_draft"]:
                shown += 1
    if supported == 0:
        label = "No supported requirements yet"
        summary = "None of the requirements are supported by your profile yet. Answering an optional question can add real evidence."
    else:
        label = f"{shown} of {supported} supported requirements shown in this resume"
        summary = label + "."
    return {"supported": supported, "shown": shown, "total": len(results), "label": label, "summary": summary}


def job_match_summary_text(score: int | None) -> str:
    if score is None:
        return "Job Match unavailable"
    return f"{score}%"
