from __future__ import annotations

import re
from datetime import date

from .textutil import (
    canonical_skill,
    clean_bullet,
    find_skills_in_text,
    format_month_date,
    iso,
    norm,
    norm_key,
    norm_ws,
    parse_date_range,
    parse_single_date,
    skill_display_name,
    title_case,
)

BULLET_CHARS = "•▪◦‣·●○■□➢➤–—*"
BULLET_RE = re.compile(r"^\s*(?:[\u2022\u2023\u25CF\u25AA\u25E6\u2043\u2219\u25A0\u25A1\u27A2\u27A4\u2013\u2014\-\*]|(?:\d{1,2}[.)]))\s+")

TITLE_WORDS = {
    "engineer", "developer", "programmer", "manager", "analyst", "designer", "scientist", "consultant", "intern",
    "internship", "lead", "architect", "associate", "director", "specialist", "coordinator", "founder", "co-founder",
    "freelancer", "researcher", "teacher", "tutor", "professor", "lecturer", "accountant", "executive", "officer",
    "administrator", "supervisor", "technician", "strategist", "marketer", "writer", "editor", "producer",
    "photographer", "artist", "trainer", "recruiter", "president", "secretary", "treasurer", "volunteer", "assistant",
    "head", "chief", "owner", "partner", "principal", "advisor", "representative", "operator", "planner", "buyer",
    "auditor", "therapist", "nurse", "doctor", "pharmacist", "lawyer", "attorney", "paralegal", "clerk", "cashier",
    "mechanic", "electrician", "cook", "chef", "server", "driver", "guard", "member", "fellow", "apprentice",
    "trainee", "contributor", "maintainer", "reviewer", "mentor", "evangelist", "advocate", "generalist",
}
SENIORITY_WORDS = {"senior", "junior", "staff", "principal", "lead", "associate", "assistant", "sr", "jr", "head", "chief", "mid", "entry"}

EMPLOYMENT_TYPES = ["full-time", "full time", "part-time", "part time", "internship", "intern", "contract", "contractor", "freelance", "temporary", "apprenticeship", "seasonal"]

INSTITUTION_KEYWORDS = [
    "university", "college", "institute", "school", "academy", "polytechnic", "iit", "nit", "iiit", "bits pilani",
    "vit", "srm", "manipal", "amity", "symbiosis", "anna university", "delhi university", "mumbai university",
    "california", "stanford", "harvard", "mit", "oxford", "cambridge", "eth", "technische", "hochschule",
]
DEGREE_KEYWORDS = [
    "bachelor", "master", "b.tech", "btech", "b.e.", "b.e ", "b.sc", "bsc", "b.s.", "b.com", "bcom", "bca", "bba",
    "m.tech", "mtech", "m.e.", "m.sc", "msc", "m.s.", "m.com", "mca", "mba", "phd", "ph.d", "doctorate", "diploma",
    "associate degree", "high school", "higher secondary", "senior secondary", "secondary school", "12th", "10th",
    "intermediate", "a-level", "a level", "undergraduate", "postgraduate", "b.a.", "m.a.", "llb", "llm", "md", "bfa", "mfa",
]
NATURAL_LANGUAGES = {
    "english", "hindi", "spanish", "french", "german", "mandarin", "chinese", "japanese", "korean", "arabic",
    "portuguese", "russian", "italian", "dutch", "tamil", "telugu", "marathi", "bengali", "gujarati", "kannada",
    "malayalam", "punjabi", "urdu", "odia", "assamese", "sanskrit", "turkish", "vietnamese", "thai", "indonesian",
    "polish", "swedish", "norwegian", "danish", "greek", "hebrew", "persian", "swahili",
}

RESULT_WORDS = [
    "reduced", "increased", "improved", "saved", "grew", "cut ", "launched", "delivered", "generated", "achieved",
    "won ", "awarded", "recognized", "recognised", "promoted", "exceeded", "boosted", "accelerated", "decreased",
    "lowered", "raised", "earned", "ranked", "selected", "published", "patent", "streamlined", "optimized",
    "optimised", "eliminated", "drove", "spearheaded", "resulted in", "impact", "successfully", "top ", "first ",
    "increased by", "reduced by", "saving", "saved",
]
IMPACT_WORDS = ["revenue", "cost", "users", "customers", "conversion", "retention", "latency", "throughput", "sla", "arr", "gmv", "sales", "margin", "downtime", "uptime", "churn", "engagement", "traffic", "efficiency", "productivity", "accuracy", "time-to-", "processing time"]
CONTRIBUTION_VERBS = [
    "built", "designed", "developed", "implemented", "created", "led", "architected", "migrated", "automated",
    "engineered", "founded", "established", "initiated", "redesigned", "optimized", "optimised", "refactored",
    "integrated", "deployed", "mentored", "owned", "drove", "spearheaded", "prototyped", "researched", "analyzed",
    "analysed", "modeled", "trained", "tested", "wrote", "authored", "coordinated", "managed", "planned", "executed",
    "collaborated", "partnered", "presented", "published", "taught", "volunteered", "organized", "organised",
    "configured", "maintained", "supported", "monitored", "troubleshot", "debugged", "documented", "introduced",
    "proposed", "identified", "conducted", "performed", "assisted", "helped", "participated", "contributed",
]

SECTION_HEADINGS: list[tuple[str, str]] = [
    ("summary", r"(professional\s+|career\s+|executive\s+)?(summary|profile|objective|statement)|about\s*(me)?|career\s+(objective|profile|summary)"),
    ("experience", r"((work|professional|relevant|industry|employment|career|technical)\s+)?(experience|history|employment|internships?)(\s*(&|and|/)\s*(internships?|projects?))?"),
    ("projects", r"((personal|academic|key|selected|technical|major|minor|side|university|school|college|research)\s+)?(projects?|project\s+(experience|work)|academic\s+projects?)(\s*(&|and|/)\s*(experience|work))?"),
    ("education", r"((academic|educational|education)\s*)?(background|qualifications?|education|academics|training)(\s*(&|and|/)\s*(trainings?|certifications?|achievements?))?|academics?"),
    ("skills", r"((technical|core|key|professional|soft|it|computer|programming)\s+)?(skills?|competencies|technologies|technical\s+(expertise|proficiency|stack)|tech\s+stack|tools\s*(&|and)\s*technologies|skills?\s*(&|and|/)\s*(tools|technologies|abilities))"),
    ("certifications", r"((licenses?|courses?|training|professional|technical)\s*)?(certifications?|certificates?|licenses?|courses?)(\s*(&|and|/)\s*(licenses?|certifications?|courses?))?|certifications?\s*(&|and)\s*licenses?"),
    ("achievements", r"((key|professional|academic|notable|selected)\s+)?(achievements?|awards?|honou?rs?|accomplishments?|recognitions?)(\s*(&|and|/)\s*(awards?|achievements?|honou?rs?))?"),
    ("additional", r"(additional(\s+information)?|languages?|publications?|patents?|volunteering|volunteer(\s+(experience|work))?|extracurricular(\s+activities)?|extra[-\s]?curricular(\s+activities)?|competitive\s+programming|interests?|hobbies|other(\s+information)?|activities(\s*(&|and)\s*interests)?|leadership\s+activities)"),
    ("contact", r"(contact(\s+(information|details))?|personal\s+(details|information))"),
]

HEADING_NORMALIZE_STRIP = re.compile(r"^[\s#*_\-•>]+|[\s#*_\-:•]+$|^\s*(?:[ivxlcdm]+|\d+)[.)]\s+", re.IGNORECASE)


def _display_date(ym: tuple[int, int | None] | None) -> str:
    if not ym:
        return ""
    y, m = ym
    return f"{y:04d}-{m:02d}" if m else f"{y:04d}"


def _parse_date_to_storage(raw: str | None, *, end: bool = False) -> str:
    if not raw:
        return ""
    p = parse_single_date(raw)
    if not p:
        return ""
    y, m = p
    if m is None:
        return f"{y:04d}"
    return f"{y:04d}-{m:02d}"


def detect_heading(line: str) -> list[str]:
    """Return the section keys if the line is a section heading."""
    if not line:
        return []
    raw = line.strip()
    if not raw or BULLET_RE.match(raw) or len(raw) > 70:
        return []
    if "@" in raw or "http" in raw.lower() or parse_date_range(raw):
        return []
    if re.search(r"\d{3,}", raw):
        return []
    cleaned = HEADING_NORMALIZE_STRIP.sub("", raw).strip()
    cleaned = re.sub(r"[^A-Za-z&/\s]", " ", cleaned)
    cleaned = norm_ws(cleaned).lower()
    if not cleaned or len(cleaned.split()) > 9:
        return []
    keys: list[str] = []
    for key, pattern in SECTION_HEADINGS:
        if re.fullmatch(pattern, cleaned):
            keys.append(key)
    return keys


def _is_bullet(line: str) -> bool:
    return bool(BULLET_RE.match(line.strip()))


def strip_bullet(line: str) -> str:
    return BULLET_RE.sub("", line.strip(), count=1).strip()


def _looks_like_title(text: str) -> bool:
    words = set(re.findall(r"[a-z]+", (text or "").lower()))
    return bool(words & TITLE_WORDS)


def _looks_like_location(text: str) -> bool:
    t = norm_ws(text)
    if not t or len(t) > 45:
        return False
    if re.fullmatch(r"(remote|hybrid|on-?site|onsite|remote \(us\)|remote, [a-z ]+)", t, re.IGNORECASE):
        return True
    if re.fullmatch(r"[A-Z][A-Za-z.\-']+(?:\s[A-Z][A-Za-z.\-']+)*,\s*(?:[A-Z]{2}|[A-Z][a-z]+(?:\s[A-Z][a-z]+)?|[A-Za-z ]+)(?:,\s*[A-Za-z ]+)?", t):
        return True
    return False


def _looks_like_url(text: str) -> bool:
    return bool(re.search(r"(https?://|www\.)[^\s]+", text or "", re.IGNORECASE)) or bool(re.search(r"[A-Za-z0-9\-]+\.(com|io|dev|me|net|org|co|app|ai|in|tech|xyz|site|vercel\.app|github\.io)(/[^\s]*)?", text or ""))


def _extract_urls(text: str) -> list[str]:
    urls = re.findall(r"(?:https?://|www\.)[^\s|,;)]+", text or "", re.IGNORECASE)
    extra = re.findall(r"(?<![/\w.@])(?:[A-Za-z0-9\-]+\.(?:com|io|dev|me|net|org|co|app|ai|in|tech|xyz|site|vercel\.app|github\.io)(?:/[^\s|,;)]*)?)", text or "", re.IGNORECASE)
    for e in extra:
        if not any(e in u for u in urls) and "@" not in e:
            urls.append(e)
    return [u.rstrip(".,;") for u in urls]


def _split_segments(text: str) -> list[str]:
    parts = re.split(r"\s*(?:\||•|·|¦)\s*", text)
    return [p.strip() for p in parts if p.strip()]


# ---------------------------------------------------------------------------
# Personal info
# ---------------------------------------------------------------------------

def extract_personal(header_lines: list[str], full_text: str) -> dict:
    personal: dict = {k: "" for k in ("name", "email", "phone", "location", "linkedin", "github", "portfolio", "website", "headline", "summary")}
    passages: dict = {}
    header_text = "\n".join(header_lines)

    # Email
    m = re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", header_text) or re.search(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", full_text)
    if m:
        personal["email"] = m.group(0)
        passages["email"] = _line_containing(header_lines or full_text.splitlines(), m.group(0))

    # Phone: prefer the header to avoid catching years/requisition numbers elsewhere
    phone = ""
    for line in (header_lines + full_text.splitlines()[:15]):
        cand = _find_phone(line)
        if cand:
            phone = cand
            passages["phone"] = line.strip()[:300]
            break
    personal["phone"] = phone

    # URLs
    for line in header_lines + full_text.splitlines()[:25]:
        for url in _extract_urls(line):
            low = url.lower()
            full = url if url.lower().startswith("http") else "https://" + url
            if "linkedin.com" in low and not personal["linkedin"]:
                personal["linkedin"] = full
                passages["linkedin"] = line.strip()[:300]
            elif "github.com" in low and not personal["github"]:
                personal["github"] = full
                passages["github"] = line.strip()[:300]
            elif not personal["website"] and "portfolio" not in low and "linkedin" not in low and "github" not in low:
                if "portfolio" in line.lower() or re.search(r"portfolio|behance|dribbble|medium\.com|notion\.site", low):
                    personal["portfolio"] = full
                    passages["portfolio"] = line.strip()[:300]
                else:
                    personal["website"] = full
                    passages["website"] = line.strip()[:300]

    # Segments for name, headline, location
    segments: list[str] = []
    for line in header_lines[:6]:
        if not line.strip():
            continue
        segments.extend(_split_segments(line))
    name = ""
    headline = ""
    location = ""
    for seg in segments:
        s = seg.strip(" -–—|")
        if not s or "@" in s or _looks_like_url(s):
            continue
        if re.search(r"\+?\d[\d\s().\-]{7,}\d", s) and len(re.sub(r"\D", "", s)) >= 7:
            continue
        low = s.lower()
        if any(k in low for k in ("linkedin", "github", "portfolio", "www.")):
            continue
        if _looks_like_location(s) and not location:
            location = s
            passages["location"] = s
            continue
        if not name and _looks_like_person_name(s):
            name = title_case(s) if s.isupper() else s
            passages["name"] = s
            continue
        if not headline and _looks_like_title(s) and not parse_date_range(s):
            headline = s
            passages["headline"] = s
            continue
    personal["name"] = name
    personal["headline"] = headline or personal["headline"]
    personal["location"] = location

    # Fallback name: look at top 3 non-heading lines of full text
    if not personal["name"]:
        first_lines = [l.strip() for l in full_text.splitlines() if l.strip()][:4]
        for line in first_lines:
            if detect_heading(line):
                continue
            if _looks_like_person_name(line):
                personal["name"] = title_case(line) if line.isupper() else line
                passages["name"] = line
                break
    if not personal["location"]:
        for line in full_text.splitlines()[:12]:
            for seg in _split_segments(line):
                if _looks_like_location(seg):
                    personal["location"] = seg.strip()
                    passages["location"] = line.strip()[:300]
                    break
            if personal["location"]:
                break
    return {"personal": {k: v for k, v in personal.items() if v}, "_field_passages": passages}


def _find_phone(line: str) -> str:
    if parse_date_range(line):
        line_wo_dates = line
    else:
        line_wo_dates = line
    for m in re.finditer(r"(?<![\w/])(?:\+?\d{1,3}[\s.\-]?)?(?:\(?\d{2,5}\)?[\s.\-]?){2,5}\d{2,4}(?![\w/])", line_wo_dates):
        cand = m.group(0).strip()
        digits = re.sub(r"\D", "", cand)
        if 9 <= len(digits) <= 15 and not re.fullmatch(r"(?:19|20)\d{2}[\s\-–—]*(?:19|20)\d{2}", cand.strip()):
            # Reject strings that are clearly date ranges
            if parse_date_range(cand) and len(digits) <= 8:
                continue
            if re.search(r"\b(19|20)\d{2}\s*[-–—]\s*(19|20)\d{2}\b", cand):
                continue
            return cand
    return ""


def _looks_like_person_name(text: str) -> bool:
    t = norm_ws(text)
    if not t or len(t) > 45:
        return False
    if any(ch.isdigit() for ch in t) or "@" in t or _looks_like_url(t) or "/" in t:
        return False
    if any(w in t.lower() for w in ("resume", "curriculum", "vitae", "summary", "profile", "experience", "education")):
        return False
    words = t.replace(".", " ").split()
    if not (1 <= len(words) <= 5):
        return False
    if _looks_like_title(t) and not (t.isupper() and len(words) <= 4):
        return False
    # Each word starts uppercase or the whole thing is uppercase
    if t.isupper():
        return all(re.fullmatch(r"[A-Z][A-Z.'\-]+", w) for w in words if len(w) > 1)
    return all(re.fullmatch(r"[A-Z][A-Za-z.'\-]*", w) for w in words)


def _line_containing(lines: list[str], needle: str) -> str:
    for l in lines:
        if needle in l:
            return l.strip()[:300]
    return ""


# ---------------------------------------------------------------------------
# Block splitting
# ---------------------------------------------------------------------------

def split_sections(text: str) -> tuple[list[str], list[tuple[list[str], list[str]]]]:
    """Return (header_lines, [(section_keys, lines)]).

    Lines before the first heading form the header block. Later headings open new blocks.
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ").replace("\xa0", " ").replace("\u200b", "")
    lines = [l.rstrip() for l in text.split("\n")]
    header_lines: list[str] = []
    blocks: list[tuple[list[str], list[str]]] = []
    current_keys: list[str] | None = None
    current_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        keys = detect_heading(stripped) if stripped else []
        if keys:
            if current_keys is not None:
                blocks.append((current_keys, current_lines))
            elif any(l.strip() for l in current_lines):
                header_lines = [l for l in current_lines]
            current_keys = keys
            current_lines = []
            continue
        if current_keys is None:
            current_lines.append(line)
        else:
            current_lines.append(line)
    if current_keys is not None:
        blocks.append((current_keys, current_lines))
    else:
        header_lines = current_lines
    return header_lines, blocks


# ---------------------------------------------------------------------------
# Experience
# ---------------------------------------------------------------------------

EMPLOYMENT_DISPLAY = {
    "full-time": "Full-time", "full time": "Full-time", "part-time": "Part-time", "part time": "Part-time",
    "internship": "Internship", "intern": "Internship", "contract": "Contract", "contractor": "Contract",
    "freelance": "Freelance", "temporary": "Temporary", "apprenticeship": "Apprenticeship", "seasonal": "Seasonal",
}


def _parse_employment_type(text: str) -> tuple[str, str]:
    low = text.lower()
    for et in EMPLOYMENT_TYPES:
        m = re.search(r"(?<![a-z])" + re.escape(et) + r"(?![a-z])", low)
        if m:
            return EMPLOYMENT_DISPLAY.get(et, et.title()), text[: m.start()] + " " + text[m.end():]
    return "", text


def _classify_experience_header(rest: str) -> dict:
    """Parse 'Title | Company | Location | Full-time' or 'Title at Company' style headers."""
    out = {"title": "", "company": "", "location": "", "employment_type": ""}
    rest = norm_ws(rest).strip(" -–—|,;")
    if not rest:
        return out
    # Split on separators first
    if re.search(r"\bat\b", rest) and "|" not in rest and "—" not in rest and " – " not in rest:
        m = re.match(r"^(?P<a>.+?)\s+at\s+(?P<b>.+)$", rest, re.IGNORECASE)
        if m:
            a, b = m.group("a").strip(), m.group("b").strip()
            if _looks_like_title(a) or not _looks_like_title(b):
                out["title"], out["company"] = a, b
            else:
                out["title"], out["company"] = b, a
            et, b2 = _parse_employment_type(out["company"])
            if et:
                out["employment_type"] = et
                out["company"] = b2.strip(" ,-–—|")
            comp = out["company"]
            m_loc = re.match(r"^(?P<co>.+?)\s*,\s*(?P<loc>[A-Z][A-Za-z.\-]+(?:\s[A-Za-z.\-]+)?)$", comp)
            non_city = {"inc", "inc.", "ltd", "ltd.", "llc", "llp", "corp", "corp.", "co", "co.", "limited", "pvt", "pvt.", "private", "technologies", "technology", "solutions", "systems", "labs", "group", "company", "consulting", "services", "software", "analytics", "global", "industries"}
            if m_loc and (_looks_like_location(m_loc.group("loc")) or (len(m_loc.group("loc").split()) <= 2 and m_loc.group("loc").lower() not in non_city)) and not any(suffix in m_loc.group("co").lower() for suffix in ("inc", "ltd", "llc", "corp")):
                out["company"] = m_loc.group("co").strip()
                out["location"] = m_loc.group("loc").strip()
            return out
    parts = _split_segments(rest)
    if len(parts) == 1 and re.search(r"\s+[–—]\s+|\s+-\s+", rest):
        parts = [p.strip() for p in re.split(r"\s+[–—]\s+|\s+-\s+", rest) if p.strip()]
    classified: dict[str, str] = {}
    leftovers: list[str] = []
    for p in parts:
        et, p2 = _parse_employment_type(p)
        if et and not classified.get("employment_type"):
            classified["employment_type"] = et
            p = p2.strip(" ,-–—|")
            if not p:
                continue
        if _looks_like_location(p) and not classified.get("location") and len(parts) > 1:
            classified["location"] = p
            continue
        if _looks_like_title(p) and not classified.get("title"):
            classified["title"] = p
            continue
        leftovers.append(p)
    if "title" in classified:
        if leftovers:
            classified["company"] = ", ".join(leftovers[:1]) if len(leftovers) == 1 else leftovers[0]
            if len(leftovers) > 1 and not classified.get("location") and _looks_like_location(leftovers[1]):
                classified["location"] = leftovers[1]
    else:
        if leftovers:
            if len(leftovers) >= 2:
                classified["title"], classified["company"] = leftovers[0], leftovers[1]
            else:
                classified["title"] = leftovers[0]
    for k in out:
        if classified.get(k):
            out[k] = classified[k]
    return out


def _looks_like_header_line(line: str, next_line: str | None, next_next: str | None = None) -> bool:
    if _is_bullet(line):
        return False
    t = norm_ws(line)
    if not t or len(t) > 130:
        return False
    if re.match(r"^(tools?|technologies|tech stack|environment|skills)\s*[:\-]", t, re.IGNORECASE):
        return False
    if re.search(r"\bat\b", t, re.IGNORECASE) and len(t) <= 90 and _looks_like_title(t.split(" at ")[0]):
        return True
    if ("|" in t or " — " in t or " – " in t) and len(t) <= 110 and _looks_like_title(t):
        return True
    if _looks_like_title(t) and len(t) <= 70 and len(t.split()) <= 9:
        # Title-like line; it is a header if it has no sentence punctuation or the next line is a date line
        if next_line is not None and parse_date_range(next_line) and not norm_ws(_remove_date_range(next_line)):
            return True
        if next_next is not None and parse_date_range(next_next) and not norm_ws(_remove_date_range(next_next)):
            return True
        if not t.endswith((".", ",", ";")):
            return True
    if next_line is not None and parse_date_range(next_line):
        # Any short line followed by a date line is a header (e.g. "Acme Corp" when title came earlier)
        if len(t) <= 70 and not t.endswith("."):
            return True
    if next_next is not None and parse_date_range(next_next):
        if len(t) <= 70 and not t.endswith("."):
            return True
    return False


def _remove_date_range(line: str) -> str:
    dr = parse_date_range(line)
    if not dr:
        return line
    s, e = dr["span"]
    return norm_ws(line[:s] + " " + line[e:])


def _classify_bullet(text: str) -> str:
    low = text.lower()
    has_metric = bool(re.search(r"\d+(?:\.\d+)?\s*(?:%|x\b|percent|k\b|m\b|bn\b|million|billion|users|customers|hours|days|minutes|seconds|ms\b)", low)) or bool(re.search(r"[$₹€£]\s?\d", text))
    if has_metric and any(w in low for w in IMPACT_WORDS):
        return "business_impact"
    if has_metric and any(w in low for w in RESULT_WORDS):
        return "business_impact"
    if any(w in low for w in RESULT_WORDS) or has_metric:
        return "achievements"
    first = low.split()[0].strip(",;:") if low.split() else ""
    if first in CONTRIBUTION_VERBS or any((" " + v + " ") in (" " + low) for v in CONTRIBUTION_VERBS[:20]):
        return "contributions"
    return "responsibilities"


def _extract_skills_list(text: str) -> list[str]:
    text = re.sub(r"^(tools?|technologies|tech(nology)? stack|environment|skills?)\s*[:\-]\s*", "", text.strip(), flags=re.IGNORECASE)
    items = re.split(r",|;|\||/|\s+and\s+", text)
    out: list[str] = []
    for it in items:
        it = it.strip(" .•-–—")
        if 1 <= len(it) <= 40 and len(it.split()) <= 5:
            out.append(it)
    return list(dict.fromkeys(out))


def extract_experience(lines: list[str]) -> tuple[list[dict], list[str]]:
    entries: list[dict] = []
    skipped: list[str] = []
    pending: dict | None = None  # header parsed, waiting for dates / second header line
    current: dict | None = None
    current_status: str = ""
    entries_passages: list[str] = []
    nonempty = False

    def finalize_pending():
        nonlocal pending
        if pending is not None:
            if pending.get("title") or pending.get("company"):
                _commit_pending(pending)
            pending = None

    def _commit_pending(p: dict) -> None:
        nonlocal pending, current, current_status
        entry = {
            "company": p.get("company", ""), "title": p.get("title", ""), "employment_type": p.get("employment_type", ""),
            "location": p.get("location", ""), "start_date": p.get("start_date", ""), "end_date": p.get("end_date", ""),
            "current": bool(p.get("current")), "responsibilities": [], "contributions": [], "achievements": [],
            "business_impact": [], "tools": [], "_passage": "", "_field_passages": {}, "_lines": p.get("lines", []),
        }
        pending = None
        entries.append(entry)
        current = entry
        current_status = "open"

    def flush_current() -> None:
        nonlocal current, current_status
        if current is not None:
            if current.get("_lines"):
                current["_passage"] = "\n".join(current["_lines"])[:900]
            current.pop("_lines", None)
            current.pop("_order", None)
            if not current.get("title") and not current.get("company"):
                entries.remove(current)
        current = None
        current_status = ""

    def patch_passage(line: str) -> None:
        if current is not None:
            current.setdefault("_lines", []).append(line.strip()[:200])

    idx = 0
    n = len(lines)
    while idx < n:
        raw = lines[idx]
        line = raw.strip()
        idx += 1
        if not line:
            continue
        nonempty = True
        next_line = lines[idx].strip() if idx < n else None
        next_next = lines[idx + 1].strip() if idx + 1 < n else None
        dr = parse_date_range(line)
        is_bullet = _is_bullet(line)

        if dr and not is_bullet:
            rest = _remove_date_range(line).strip(" |–—-–—,;")
            if not rest or _looks_like_location(rest) or re.fullmatch(r"(full[- ]?time|part[- ]?time|internship|contract|remote|hybrid|on[- ]?site)", rest, re.IGNORECASE):
                # Date-only line: attaches to pending or current
                target = pending if pending is not None else current
                if target is not None:
                    _apply_dates(target, dr)
                    if pending is not None:
                        target.setdefault("lines", []).append(line[:200])
                        _commit_pending(target)
                    else:
                        patch_passage(line)
                    if rest and _looks_like_location(rest) and not target.get("location"):
                        target["location"] = rest
                continue
            # Inline header with dates
            finalize_pending()
            flush_current()
            info = _classify_experience_header(rest)
            info.update({"start_date": _display_date(dr["start"]), "end_date": _display_date(dr["end"]) if not dr["current"] else "", "current": bool(dr["current"]), "lines": [line[:200]]})
            _commit_pending(info)
            continue

        if is_bullet:
            content = strip_bullet(line)
            if not content:
                continue
            # Label lines inside experience
            m = re.match(r"^(tools?|technologies|tech stack|environment)\s*[:\-]\s*(.+)$", content, re.IGNORECASE)
            if m and current is not None:
                current["tools"].extend(_extract_skills_list(m.group(2)))
                patch_passage(line)
                continue
            m2 = re.match(r"^tools?\s*[:\-]\s*(.+)$", content, re.IGNORECASE)
            if m2 and current is not None:
                current["tools"].extend(_extract_skills_list(m2.group(1)))
                patch_passage(line)
                continue
            if pending is not None:
                _commit_pending(pending)
            if current is None:
                # bullet without any header — ignore for structure, flag later
                continue
            clean = clean_bullet(content)
            if not clean:
                continue
            bucket = _classify_bullet(clean)
            current[bucket].append(clean)
            current.setdefault("_order", []).append(bucket)
            patch_passage(line)
            continue

        # Label line without bullet, e.g., "Tools: Python, Go"
        m = re.match(r"^(tools?|technologies|tech stack|environment)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if m and current is not None:
            current["tools"].extend(_extract_skills_list(m.group(2)))
            patch_passage(line)
            continue

        # Continuation of previous bullet?
        if current is not None and pending is None and current_status == "open" and not _looks_like_header_line(line, next_line, next_next):
            last_bucket = _last_bullet_bucket(current)
            if last_bucket:
                # Append wrapped text to the last bullet
                arr = current[last_bucket]
                if arr:
                    arr[-1] = clean_bullet(arr[-1] + " " + line)
                    patch_passage(line)
                    continue

        if _looks_like_header_line(line, next_line, next_next):
            # Could this be a second line (company) for a pending header that has only a title?
            if pending is not None and pending.get("title") and not pending.get("company") and not pending.get("start_date"):
                p = pending
                # If this line looks like a company line (not a title-like line, or has location separators)
                if not _looks_like_title(line) or "|" in line or _looks_like_location(line) or _looks_like_company_line(line):
                    info = _classify_experience_header(" | ".join(x for x in [p.get("title", ""), line] if x))
                    # Title from pending should stay first
                    info["title"] = p.get("title", "") or info.get("title", "")
                    if not info.get("company"):
                        info["company"] = line.strip()
                    info["lines"] = p.get("lines", []) + [line[:200]]
                    pending = info
                    continue
            if pending is not None:
                # Pending header without dates; commit if it has title/company, then start new
                if pending.get("title") or pending.get("company"):
                    _commit_pending(pending)
            flush_current()
            info = _classify_experience_header(_remove_date_range(line) if dr else line)
            info["lines"] = [line[:200]]
            if dr:
                info.update({"start_date": _display_date(dr["start"]), "end_date": _display_date(dr["end"]) if not dr["current"] else "", "current": bool(dr["current"])})
                _commit_pending(info)
            else:
                pending = info
            continue

        # Not a header and not a bullet: if pending exists treat as its title/company; else append to last bullet
        if pending is not None:
            if not pending.get("title"):
                pending["title"] = line[:100]
                pending["lines"].append(line[:200])
            elif not pending.get("company"):
                pending["company"] = line[:100]
                pending["lines"].append(line[:200])
            continue
        if current is not None:
            last_bucket = _last_bullet_bucket(current)
            if last_bucket and current[last_bucket]:
                current[last_bucket][-1] = clean_bullet(current[last_bucket][-1] + " " + line)
            else:
                bucket = _classify_bullet(line)
                current[bucket].append(clean_bullet(line))
                current.setdefault("_order", []).append(bucket)
            patch_passage(line)

    finalize_pending()
    flush_current()
    # Drop entries with neither title nor company
    entries = [e for e in entries if e.get("title") or e.get("company")]
    # Attach entry-level passage & field passages
    for e in entries:
        pas = e.get("_passage") or ""
        e["_field_passages"] = {k: pas for k in ("company", "title", "employment_type", "location", "start_date", "end_date")}
        e["_passage"] = pas or (f"{e.get('title', '')} {e.get('company', '')}".strip())
    if nonempty and not entries:
        skipped.append("Experience: could not clearly identify any roles. Add roles manually or paste a clearer section.")
    return entries, skipped


def _last_bullet_bucket(entry: dict) -> str | None:
    # Track order loosely: arrays are stored separately, so use a private order list
    order = entry.setdefault("_order", [])
    if not order:
        return None
    return order[-1]


def _apply_dates(target: dict, dr: dict) -> None:
    target["start_date"] = _display_date(dr["start"])
    target["current"] = bool(dr["current"])
    target["end_date"] = _display_date(dr["end"]) if not dr["current"] else ""


def _looks_like_company_line(line: str) -> bool:
    t = norm_ws(line)
    if not t or len(t) > 80:
        return False
    if _looks_like_title(t) and len(t.split()) <= 4 and "|" not in t and "," not in t:
        # e.g. "Acme Corp" vs "Software Engineer" — company-like if ends with corp/inc/ltd/llc/technologies/solutions/labs/consulting/limited/pvt
        return bool(re.search(r"\b(inc|corp|corporation|ltd|limited|llc|llp|pvt|private|technologies|technology|solutions|systems|labs?|consulting|services|group|company|co\.?|studio|studios|bank|university|foundation|analytics|software|infotech|global|industries|enterprises)\b", t, re.IGNORECASE))
    return True


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

PROJECT_FIELD_LABELS = [
    ("problem", r"problem|challenge\s+addressed|context|motivation"),
    ("challenges", r"challenges?|constraints?|difficulties"),
    ("solution", r"solution|approach"),
    ("contribution", r"(?:personal|my|key)\s+contribution|contribution|role|what\s+i\s+(?:did|built)"),
    ("results", r"results?|impact|outcome|outcomes|achievements?|accomplishments?"),
    ("tools", r"tools?|technologies|tech\s+stack|stack|built\s+with|environment"),
    ("description", r"description|overview|about|summary"),
]
PROJECT_LABEL_TO_FIELD = {}
for _f, _pat in PROJECT_FIELD_LABELS:
    PROJECT_LABEL_TO_FIELD[_f] = _pat


def _match_label(text: str) -> tuple[str | None, str]:
    m = re.match(r"^([A-Za-z ]{3,25})\s*[:\-–—]\s*(.+)$", text.strip())
    if not m:
        return None, text.strip()
    label = norm_ws(m.group(1)).lower()
    rest = m.group(2).strip()
    for f, pat in PROJECT_FIELD_LABELS:
        if re.fullmatch(pat, label):
            return f, rest
    return None, text.strip()


def _project_tools_from_text(text: str) -> list[str]:
    """Extract tool names from a tools line or trailing tech segment."""
    parts = re.split(r",|;|\||\band\b|/", text)
    out: list[str] = []
    for p in parts:
        p = p.strip(" .•-–—()")
        if not p or len(p) > 32 or len(p.split()) > 4:
            continue
        canon = canonical_skill(p)
        from .textutil import ALIAS_TO_CANONICAL

        if norm(p) in ALIAS_TO_CANONICAL:
            out.append(skill_display_name(canon))
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9.+#\- ]{1,30}", p):
            out.append(p)
    return list(dict.fromkeys(out))


def _looks_like_tools_segment(text: str) -> bool:
    """True when a header segment is a comma/&-separated list of technologies."""
    from .textutil import ALIAS_TO_CANONICAL

    segs = [x.strip(" .()") for x in re.split(r",|;|\||\band\b|&|/", text) if x.strip(" .()")]
    if not segs:
        return False
    hits = 0
    for seg in segs:
        if norm(seg) in ALIAS_TO_CANONICAL:
            hits += 1
    return hits >= max(1, (len(segs) + 1) // 2) and hits >= 1


def _project_header(line: str) -> dict:
    """Parse a project header: Name | Tools | dates | link | description."""
    info = {"name": "", "start_date": "", "end_date": "", "current": False, "tools": [], "link": "", "description": ""}
    text = line.strip()
    dr = parse_date_range(text)
    if dr:
        info["start_date"] = _display_date(dr["start"])
        info["current"] = bool(dr["current"])
        info["end_date"] = _display_date(dr["end"]) if not dr["current"] else ""
        text = _remove_date_range(text)
    urls = _extract_urls(text)
    if urls:
        info["link"] = urls[0] if urls[0].lower().startswith("http") else "https://" + urls[0]
        for u in urls:
            text = text.replace(u, " ")
    text = norm_ws(text).strip(" |–—-,;")
    parts = _split_segments(text)
    if not parts:
        return info
    first = parts[0]
    # Name may be "Name — Description" / "Name: Description" / "Name (Tools)"
    m = re.match(r"^(?P<name>[^:–—]{2,80}?)\s*(?:[–—]\s+|\s+-\s+|:\s+)(?P<rest>.+)$", first)
    if m and not re.search(r"\b(using|built|developed|designed|created|implemented)\b", m.group("name"), re.IGNORECASE):
        info["name"] = m.group("name").strip(" -–—")
        rest_val = m.group("rest").strip()
        # "Project — Company/Organisation" (short noun phrase) is context, not a description.
        if len(rest_val.split()) <= 5 and not rest_val.endswith((".", "!", "?")) and not re.search(
            r"\b(built|developed|designed|created|using|with|for|that|which|to|app|tool|platform|system|pipeline|website|model|dashboard)\b",
            rest_val, re.IGNORECASE,
        ):
            info["organization"] = rest_val
        else:
            info["description"] = rest_val
    else:
        info["name"] = first.strip()
        # Parenthesised tools after name: "Project X (Python, React)"
        pm = re.match(r"^(?P<name>[^(]+?)\s*\((?P<tools>[^)]+)\)\s*(?P<rest>.*)$", first)
        if pm:
            info["name"] = pm.group("name").strip()
            info["tools"].extend(_project_tools_from_text(pm.group("tools")))
            if pm.group("rest").strip():
                info["description"] = pm.group("rest").strip()
    for extra in parts[1:]:
        low = extra.lower()
        if re.match(r"^(tech(nology)?\s*(stack)?|tools?|stack|built\s+with)\s*[:\-]", low):
            info["tools"].extend(_project_tools_from_text(re.sub(r"^[^:]+:\s*", "", extra)))
        elif _looks_like_tools_segment(extra):
            info["tools"].extend(_project_tools_from_text(extra))
        elif _looks_like_location(extra) and "remote" not in low:
            # Often a course/organisation rather than location; treat as organisation context
            if not info.get("organization"):
                info["organization"] = extra
        elif re.search(r"\b(using|built with|with)\b", low) and len(extra.split()) <= 12:
            info["tools"].extend(_project_tools_from_text(re.sub(r"^.*?\b(using|with)\b\s*", "", extra, flags=re.IGNORECASE)))
        elif not info["description"]:
            info["description"] = extra
        elif not info.get("organization"):
            info["organization"] = extra
    return info


def _looks_like_project_header(line: str, next_line: str | None, prev_had_content: bool) -> bool:
    t = norm_ws(line)
    if not t or _is_bullet(line) or len(t) > 140:
        return False
    label_field, _ = _match_label(t)
    if label_field and re.match(r"^(problem|challenge|solution|contribution|results?|impact|outcome|tools?|technologies|tech\s+stack|description|overview|my\s+contribution|personal\s+contribution)\b", t, re.IGNORECASE):
        return False
    if parse_date_range(t) and _remove_date_range(t):
        return True
    if _looks_like_url(t) and len(t) < 120:
        # A line that is just a link belongs to the current project
        if _extract_urls(t) and len(norm_ws(re.sub(r"(?:https?://)?(?:www\.)?[^\s]+", "", t))) < 3:
            return False
    if ("|" in t or " — " in t or " – " in t) and len(t) <= 110 and not t.endswith("."):
        return True
    if t.endswith((".", ",", ";")) and len(t) > 60:
        return False
    if t[0].islower():
        return False
    if len(t) <= 60 and (not prev_had_content or len(t.split()) <= 9):
        if _looks_like_title(t) and len(t.split()) > 6 and not ("|" in t):
            return False
        return True
    return False


def extract_projects(lines: list[str]) -> tuple[list[dict], list[str]]:
    skipped: list[str] = []
    projects: list[dict] = []
    current: dict | None = None
    current_lines: list[str] = []
    current_has_body = False
    nonempty = False

    def new_project(info: dict) -> dict:
        nonlocal current, current_lines, current_has_body
        current = {
            "name": info.get("name", ""), "start_date": info.get("start_date", ""), "end_date": info.get("end_date", ""),
            "current": bool(info.get("current")), "description": info.get("description", ""), "problem": "",
            "contribution": "", "challenges": "", "solution": "", "results": "", "link": info.get("link", ""),
            "organization": info.get("organization", ""), "tools": list(info.get("tools") or []),
            "_lines": [], "_field_passages": {}, "_tools_extra": [],
        }
        current_has_body = False
        return current

    def append_field(field: str, text: str, sep: str = " ") -> None:
        nonlocal current_has_body
        if current is None or not text:
            return
        text = clean_bullet(text)
        if not text:
            return
        if field == "tools":
            current["tools"].extend(_project_tools_from_text(text))
        elif field == "link":
            if not current["link"]:
                current["link"] = text
        else:
            existing = current.get(field) or ""
            if not existing:
                current[field] = text
            elif norm_key(existing) != norm_key(text) and not existing.lower().endswith(text.lower()):
                if field in ("description", "contribution", "challenges", "solution", "results") and len(existing) < 30 and not existing.endswith((".", "!", "?")):
                    current[field] = existing + sep + text
                elif field in ("description", "contribution", "challenges", "solution", "results"):
                    current[field] = existing + sep + text
                elif field == "problem":
                    current[field] = existing + sep + text
        current_has_body = True

    def flush() -> None:
        nonlocal current, current_lines, current_has_body
        if current is not None and (current.get("name") or current.get("description") or current.get("contribution")):
            current["_passage"] = "\n".join(current_lines)[:900]
            if not current.get("name"):
                first_text = current.get("description") or current.get("contribution") or "Project"
                current["name"] = " ".join(first_text.split()[:6]).strip(" .,")
            current["tools"] = list(dict.fromkeys(current.get("tools") or []))
            current["_field_passages"] = {k: current["_passage"] for k in ("name", "start_date", "end_date", "description", "problem", "contribution", "challenges", "solution", "results", "link", "organization")}
            for k in ("_lines", "_tools_extra"):
                current.pop(k, None)
            projects.append(current)
        current = None
        current_lines = []
        current_has_body = False

    idx = 0
    n = len(lines)
    while idx < n:
        raw = lines[idx]
        line = raw.strip()
        idx += 1
        if not line:
            continue
        nonempty = True
        next_line = lines[idx].strip() if idx < n else None
        dr = None
        is_bullet = _is_bullet(line)

        if not is_bullet:
            dr = parse_date_range(line)
            rest_wo_date = _remove_date_range(line) if dr else line
            # Label line (with or without bullet)
            field, content = _match_label(line)
            if field and current is not None:
                current_lines.append(line[:200])
                append_field(field, content)
                continue
            if field and current is None and field in ("description", "contribution", "problem", "solution"):
                # Label without header: create unnamed project
                new_project(_project_header("Project"))
                current_lines.append(line[:200])
                append_field(field, content)
                continue
            if dr and not norm_ws(rest_wo_date):
                if current is not None:
                    current["start_date"] = _display_date(dr["start"])
                    current["current"] = bool(dr["current"])
                    current["end_date"] = _display_date(dr["end"]) if not dr["current"] else ""
                    current_lines.append(line[:200])
                continue
            if _looks_like_project_header(line, next_line, current_has_body):
                flush()
                info = _project_header(line)
                new_project(info)
                current_lines = [line[:200]]
                # Second line may hold tools/dates for a two-line header
                continue
            if current is not None:
                current_lines.append(line[:200])
                # A plain line after the header: description if empty, else continuation of last field
                if not current.get("description") and not current_has_body:
                    append_field("description", line)
                elif _looks_like_title(line) or len(line) < 80:
                    append_field("description", line)
                else:
                    append_field("description", line)
                continue
            continue

        # Bullet line
        if current is None:
            continue
        content = strip_bullet(line)
        if not content:
            continue
        current_lines.append(line[:200])
        field, rest = _match_label(content)
        if field:
            append_field(field, rest)
            continue
        low = content.lower()
        if re.search(r"\b(resulted in|leading to|which led to|impact(ed)?|improved|reduced|increased|saved|achieved|won|grew|cut)\b", low) and re.search(r"\d", low):
            append_field("results", content)
        elif re.search(r"\b(problem|issue|needed|manual|slow|bottleneck|pain point)\b", low) and not current.get("problem") and current.get("contribution"):
            append_field("problem", content)
        elif re.search(r"\b(challenge|constraint|difficult|limitation)\b", low) and not current.get("challenges"):
            append_field("challenges", content)
        else:
            first = low.split()[0].strip(",;:")
            if first in CONTRIBUTION_VERBS or (current.get("contribution") and not current.get("description")):
                append_field("contribution", content)
            elif not current.get("description") and not current.get("contribution"):
                append_field("description", content)
            else:
                append_field("contribution", content)

    flush()
    if nonempty and not projects:
        skipped.append("Projects: could not clearly identify any projects. Add them manually.")
    return projects, skipped


# ---------------------------------------------------------------------------
# Education
# ---------------------------------------------------------------------------

DEGREE_FIELD_RE = re.compile(
    r"(?:bachelor(?:'s)?(?:\s+of|\s+in)?|master(?:'s)?(?:\s+of|\s+in)?|b\.?\s?tech|m\.?\s?tech|b\.?\s?e\.?|m\.?\s?e\.?|b\.?\s?sc|m\.?\s?sc|b\.?\s?com|m\.?\s?com|b\.?\s?s\.?|m\.?\s?s\.?|bca|mca|bba|mba|ph\.?\s?d|diploma|associate(?:\s+degree)?|high school|higher secondary|senior secondary|intermediate|12th|10th)\s*(?:\([^)]*\))?\s*(?:in|of)\s+([A-Za-z&,\- ]{2,60})",
    re.IGNORECASE,
)
GRADE_RE = re.compile(r"(?:CGPA|C\.G\.P\.A|GPA|G\.P\.A|Percentage|Grade|Score)\s*[:\-–]?\s*(\d+(?:\.\d+)?\s*(?:/\s*\d+(?:\.\d+)?)?\s*%?)|(\d+(?:\.\d+)?)\s*(?:/\s*10\s*)?(?:CGPA|GPA)", re.IGNORECASE)
EDU_ACHIEVEMENT_HINTS = re.compile(r"(dean'?s\s+list|scholarship|gold\s+medal|silver\s+medal|bronze\s+medal|honou?rs?|distinction|topper|rank(?:ed)?|merit|fellowship|relevant\s+coursework|coursework|award|winner|finalist|valedictorian)", re.IGNORECASE)


def _is_institution_line(text: str) -> bool:
    low = text.lower()
    return any(k in low for k in INSTITUTION_KEYWORDS) and not _is_degree_line(text)


def _is_degree_line(text: str) -> bool:
    low = " " + text.lower() + " "
    for k in DEGREE_KEYWORDS:
        kk = k.strip().lower()
        if len(kk) <= 4:
            if re.search(r"(?<![a-z])" + re.escape(kk) + r"(?![a-z])", low):
                return True
        elif kk in low:
            return True
    return False


def _future_or_expected(text: str, end_display: str) -> bool:
    low = text.lower()
    if re.search(r"\b(expected|expecting|pursuing|ongoing|in progress|anticipated|graduating)\b", low):
        return True
    if end_display:
        p = parse_single_date(end_display)
        if p:
            y, m = p
            today = date.today()
            if y > today.year or (y == today.year and (m is None or m >= today.month)):
                return True
    return False


def extract_education(lines: list[str]) -> tuple[list[dict], list[str]]:
    skipped: list[str] = []
    entries: list[dict] = []
    current: dict | None = None
    current_lines: list[str] = []
    nonempty = False

    def new_entry() -> dict:
        nonlocal current, current_lines
        current = {
            "institution": "", "degree": "", "field": "", "start_date": "", "end_date": "", "current": False,
            "expected": False, "grade": "", "location": "", "achievements": [], "_lines": [], "_field_passages": {},
        }
        current_lines = []
        return current

    def flush() -> None:
        nonlocal current
        if current is not None and (current.get("institution") or current.get("degree")):
            pas = "\n".join(current_lines)[:800]
            current["_passage"] = pas
            current["_field_passages"] = {k: pas for k in ("institution", "degree", "field", "start_date", "end_date", "grade", "location")}
            current.pop("_lines", None)
            entries.append(current)
        current = None

    def ensure_entry() -> dict:
        return current if current is not None else new_entry()

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        nonempty = True
        if _is_bullet(line):
            e = ensure_entry()
            current_lines.append(line[:200])
            content = strip_bullet(line)
            if content:
                e["achievements"].append(clean_bullet(content))
            continue
        low = line.lower()
        dr = parse_date_range(line)
        # Parse dates on this line
        start_disp = _display_date(dr["start"]) if dr else ""
        end_disp = _display_date(dr["end"]) if dr and not dr["current"] else ""
        is_cur = bool(dr and dr["current"])
        rest = _remove_date_range(line) if dr else line
        rest = norm_ws(rest).strip(" |–—-,;")
        grade_m = GRADE_RE.search(rest)
        grade = ""
        if grade_m:
            grade = (grade_m.group(1) or grade_m.group(2) or "").strip()
            grade = re.sub(r"\s+", " ", grade)
            rest = norm_ws(GRADE_RE.sub("", rest)).strip(" |–—-,;")
        if not rest and grade:
            e = ensure_entry()
            current_lines.append(line[:200])
            if not e.get("grade"):
                e["grade"] = grade
            continue
        if not rest and dr:
            # Date-only line
            e = ensure_entry()
            current_lines.append(line[:200])
            if start_disp:
                e["start_date"] = start_disp
                e["end_date"] = end_disp
                e["current"] = is_cur
                e["expected"] = is_cur or _future_or_expected("", end_disp)
            continue
        if not rest:
            continue
        # Split into segments and classify pieces
        segs = _split_segments(rest)
        if len(segs) == 1 and re.search(r",\s", rest) and (_is_degree_line(rest) and _is_institution_line(rest)):
            # "B.Tech in CS, XYZ University" → split on first comma after degree
            m = re.match(r"^(.*?(?:in|of)\s+[A-Za-z&,\- ]+?),\s*([A-Z][^,]*)$", rest)
            if m:
                segs = [m.group(1).strip(), m.group(2).strip()]
        inst_text = ""
        degree_text = ""
        field_text = ""
        other_texts: list[str] = []
        for seg in segs:
            s = seg.strip(" -–—,;")
            if not s:
                continue
            if _is_institution_line(s) and not inst_text:
                inst_text = s
                # Institution segment may also carry location after comma
                m_loc = re.search(r",\s*([A-Z][A-Za-z.\- ]+)$", s)
                if m_loc and _looks_like_location(m_loc.group(1)) and not any(k in m_loc.group(1).lower() for k in INSTITUTION_KEYWORDS):
                    pass
                continue
            if _is_degree_line(s) and not degree_text:
                degree_text = s
                field_text = _extract_degree_field(s)
                continue
            if _looks_like_location(s) and not s[0].isdigit():
                if current is not None and not current.get("location"):
                    current["location"] = s
                continue
            other_texts.append(s)

        # Decide if this line starts a new entry
        starts_new = False
        if current is not None:
            if inst_text and current.get("institution") and norm_key(inst_text) != norm_key(current["institution"]):
                starts_new = True
            elif inst_text and not current.get("institution"):
                starts_new = False
            elif degree_text and not inst_text and current.get("degree") and not current.get("institution") and not current.get("degree") == degree_text:
                # Two degree lines in a row with no institution between: likely same entry's degree + field details
                starts_new = False
            elif (start_disp or end_disp) and (current.get("start_date") or current.get("end_date")) and norm_key(rest) and not _is_degree_line(rest) and not _is_institution_line(rest):
                starts_new = True
        if starts_new:
            flush()
        e = ensure_entry()
        current_lines.append(line[:200])
        if inst_text:
            e["institution"] = inst_text
        if degree_text:
            e["degree"] = degree_text
            # If the degree text is just "Bachelor of Technology" the field may come from a separate "in CS" line
            if field_text:
                e["field"] = field_text
            elif e.get("field"):
                pass
            else:
                # "Bachelor of Science" with field on next line "in Computer Science"
                pass
            # Remove field suffix from degree? Keep full degree text (e.g. "B.Tech in Computer Science")
        if field_text and not e.get("field"):
            e["field"] = field_text
        if dr:
            e["start_date"] = start_disp or e.get("start_date", "")
            e["end_date"] = end_disp
            e["current"] = is_cur
            e["expected"] = is_cur or _future_or_expected(line, end_disp)
        if grade and not e.get("grade"):
            e["grade"] = grade
        for o in other_texts:
            if _is_degree_line(o) and not e.get("degree"):
                e["degree"] = o
            elif "in " in o.lower() and e.get("degree") and not e.get("field") and len(o) < 70:
                fm = re.search(r"\b(?:in|of)\s+([A-Za-z&,\- ]{2,60})$", o, re.IGNORECASE)
                if fm:
                    e["field"] = fm.group(1).strip()
                else:
                    e["achievements"].append(clean_bullet(o))
            elif EDU_ACHIEVEMENT_HINTS.search(o):
                e["achievements"].append(clean_bullet(o))
            elif not e.get("institution") and len(o) <= 90 and not o.endswith("."):
                o_clean = norm_ws(o)
                if _looks_like_location(o_clean):
                    e["location"] = o_clean
                else:
                    e["institution"] = o_clean
            elif not e.get("degree") and len(o) <= 90:
                e["degree"] = norm_ws(o)
            elif EDU_ACHIEVEMENT_HINTS.search(o) or len(o) < 160:
                e["achievements"].append(clean_bullet(o))
        if e.get("end_date") and not e.get("expected"):
            e["expected"] = _future_or_expected(" ".join(current_lines), e["end_date"])
            if e["expected"]:
                e["current"] = True
    flush()
    if nonempty and not entries:
        skipped.append("Education: could not clearly identify any qualifications. Add them manually.")
    return entries, skipped


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

def _parse_skill_item(raw: str) -> dict | None:
    item = raw.strip().strip(" .;•-–—")
    if not item or len(item) > 45:
        return None
    if len(item.split()) > 6:
        return None
    # strip trailing parenthetical experience "(3 yrs)" / "(Advanced)" / "– 5 years"
    proficiency = ""
    years = None
    m = re.search(r"\s*[\(\-–—,:]\s*([^)]*?(?:years?|yrs?|months?)[^)]*)\)?\s*$", item, re.IGNORECASE)
    if m:
        ym = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)", m.group(1), re.IGNORECASE)
        if ym:
            years = float(ym.group(1))
            if years.is_integer():
                years = int(years)
        item = item[: m.start()].strip(" -–—,:(")
    pm = re.search(r"\s*\(([^)]+)\)\s*$", item)
    if pm and len(pm.group(1)) <= 25:
        proficiency = pm.group(1).strip()
        item = item[: pm.start()].strip()
    if not item or len(item) > 40:
        return None
    if re.search(r"\b(and|with|the|for|using|experience|knowledge|ability|strong|good|familiar|proficient|excellent)\b", item, re.IGNORECASE) and len(item.split()) > 2 and canonical_skill(item) == norm(item):
        return None
    canon = canonical_skill(item)
    from .textutil import ALIAS_TO_CANONICAL

    name = skill_display_name(canon) if norm(item) in ALIAS_TO_CANONICAL else (" ".join(w.capitalize() if w.islower() and len(w) > 3 else w for w in item.split()))
    return {"name": name, "_canonical": canon, "proficiency": proficiency, "years_experience": years}


def extract_skills(lines: list[str]) -> tuple[list[dict], list[dict], list[str]]:
    """Return (skills, natural_languages, skipped)."""
    skills: list[dict] = []
    natural_languages: list[dict] = []
    skipped: list[str] = []
    seen: set[str] = set()
    nonempty = False
    text_lines = [l.strip() for l in lines if l.strip()]
    if not text_lines:
        return [], [], []
    nonempty = True
    for raw in text_lines:
        line = raw.strip()
        is_group = False
        group_label = ""
        if _is_bullet(line):
            line = strip_bullet(line)
        m = re.match(r"^(?P<label>[A-Za-z][A-Za-z /&+#.\-]{1,35})\s*[:\-–—]\s*(?P<items>.+)$", line)
        if m and len(m.group("label").split()) <= 5:
            group_label = m.group("label").strip()
            line = m.group("items").strip()
            is_group = True
        # Remove trailing period
        line = line.rstrip(".")
        raw_items = [p.strip() for p in re.split(r",|;|\||\u2022|·", line) if p.strip()]
        if len(raw_items) == 1 and " and " in raw_items[0]:
            raw_items = [p.strip() for p in re.split(r"\s+and\s+", raw_items[0]) if p.strip()]
        parsed_items = []
        for ri in raw_items:
            # "Go – 3 years" style with colon per item
            p = _parse_skill_item(ri)
            if p:
                parsed_items.append(p)
        if not parsed_items:
            # A prose line that is not a list — skip and flag if it looks like content
            if len(line) > 30:
                skipped.append("Skills: some text could not be parsed into individual skills and was skipped")
            continue
        # Natural languages check
        if group_label.lower() in ("languages", "language", "spoken languages") or all(norm(p["name"]) in NATURAL_LANGUAGES for p in parsed_items):
            if all(norm(p["name"]) in NATURAL_LANGUAGES for p in parsed_items):
                for p in parsed_items:
                    natural_languages.append({"name": p["name"].title(), "proficiency": p["proficiency"] or "", "_passage": line[:300]})
                continue
        for p in parsed_items:
            key = p["_canonical"] or norm_key(p["name"])
            if not key or key in seen:
                continue
            seen.add(key)
            skills.append({"name": p["name"], "proficiency": p["proficiency"], "years_experience": p["years_experience"], "_passage": line[:300], "_group": group_label if is_group else ""})
    # If the section had content but nothing parsed at all
    if nonempty and not skills and not natural_languages and not skipped:
        skipped.append("Skills: could not clearly identify skills; add them manually.")
    return skills, natural_languages, list(dict.fromkeys(skipped))


# ---------------------------------------------------------------------------
# Certifications
# ---------------------------------------------------------------------------

ISSUER_HINTS = ["google", "aws", "amazon", "microsoft", "azure", "coursera", "udemy", "edx", "meta", "ibm", "oracle", "cisco", "pmi", "scrum", "scrum.org", "linux foundation", "linkedin", "hackerrank", "nptel", "great learning", "simplilearn", "datacamp", "deeplearning.ai", "anthropic", "openai", "hashicorp", "cncf", "comptia", "isaca", "isc2", "autodesk", "adobe", "salesforce", "vmware", "red hat", "sas", "tableau", "tensorflow", "freecodecamp", "codecademy", "upgrad", "iit", "nit", "university", "institute"]


def _cert_from_line(line: str) -> dict | None:
    text = strip_bullet(line).strip()
    if not text or len(text) < 3:
        return None
    info = {"name": "", "issuer": "", "issue_date": "", "expiration_date": "", "credential_url": "", "_passage": text[:400]}
    urls = _extract_urls(text)
    if urls:
        info["credential_url"] = urls[0] if urls[0].lower().startswith("http") else "https://" + urls[0]
        for u in urls:
            text = text.replace(u, " ")
    # Expiry
    low = text.lower()
    exp_m = re.search(r"(?:expires?|expiry|expiration|valid\s+(?:until|through|till)|valid\s+thru)\s*[:\-]?\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4})", low)
    if exp_m:
        info["expiration_date"] = _parse_date_to_storage(exp_m.group(0).split(" ", 1)[-1] if False else re.sub(r"^[a-z ]+[:\-]?\s*", "", exp_m.group(0), flags=re.IGNORECASE))
        text = text[: exp_m.start()] + " " + text[exp_m.end():]
    iss_m = re.search(r"(?:issued?\s+(?:on|by)?|date\s+of\s+issue)\s*[:\-]?\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4})", low)
    if iss_m:
        val = re.sub(r"^[a-z ]+[:\-]?\s*", "", iss_m.group(0), flags=re.IGNORECASE)
        # remove leading words like "issued on"
        parsed = parse_single_date(val)
        if parsed:
            info["issue_date"] = _parse_date_to_storage(val)
            text = text[: iss_m.start()] + " " + text[iss_m.end():]
    dr = parse_date_range(text)
    if dr:
        info["issue_date"] = info["issue_date"] or _display_date(dr["start"])
        if not dr["current"] and not info["expiration_date"]:
            info["expiration_date"] = _display_date(dr["end"])
        s, e = dr["span"]
        text = text[:s] + " " + text[e:]
    # Single dates remaining: first → issue, second → expiration
    singles = list(re.finditer(r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|\b(?:19|20)\d{2}\b)", text, re.IGNORECASE))
    for sm in singles:
        val = sm.group(0)
        # Skip if it is part of a name like "AWS Certified ... 2023"? Years in parentheses are dates.
        stored = _parse_date_to_storage(val)
        if not stored:
            continue
        if stored and not info["issue_date"] and len(singles) >= 1:
            # Use the last date in parentheses as issue date if special chars around
            info["issue_date"] = stored
        elif stored and not info["expiration_date"]:
            info["expiration_date"] = stored
        text = text.replace(val, " ")
    text = norm_ws(text).strip(" |–—-,;()")
    # Split segments name / issuer
    parts = [p.strip(" ()") for p in re.split(r"\s*(?:\||—|–| - |,|\bby\b)\s*", text) if p.strip(" ()")]
    if not parts:
        return None
    name = parts[0]
    issuer = ""
    remaining = []
    for p in parts[1:]:
        if not issuer and any(h in p.lower() for h in ISSUER_HINTS):
            issuer = p
        else:
            remaining.append(p)
    # If name contains "Certified ... (Issuer)" leftover
    if not issuer and remaining:
        issuer = remaining[0]
    info["name"] = name.strip()
    info["issuer"] = issuer.strip()
    if len(info["name"]) < 2:
        return None
    return info


def extract_certifications(lines: list[str]) -> tuple[list[dict], list[str]]:
    certs: list[dict] = []
    skipped: list[str] = []
    nonempty = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        nonempty = True
        if len(line) <= 2 or detect_heading(line):
            continue
        c = _cert_from_line(line)
        if c and c["name"]:
            certs.append(c)
    if nonempty and not certs:
        skipped.append("Certifications: could not clearly identify any certifications. Add them manually.")
    return certs, skipped


# ---------------------------------------------------------------------------
# Achievements / awards
# ---------------------------------------------------------------------------

def _achievement_from_line(line: str) -> dict | None:
    text = strip_bullet(line).strip()
    if not text or len(text) < 3:
        return None
    info = {"name": "", "description": text, "issuer": "", "date": "", "action": "", "result": "", "scale": "", "time_period": "", "measurement": "", "_passage": text[:400]}
    work = text
    # Parenthesised year or trailing date
    dates = list(re.finditer(r"\(((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|(?:19|20)\d{2})\)", work, re.IGNORECASE))
    if dates:
        info["date"] = _parse_date_to_storage(dates[0].group(1))
        work = work[: dates[0].start()] + work[dates[0].end():]
    else:
        # "Name — Issuer, Jan 2023" style: date at end after comma/dash
        m = re.search(r"(?:,|\s[–—]\s|\s-\s)\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|(?:19|20)\d{2})\s*$", work, re.IGNORECASE)
        if m:
            info["date"] = _parse_date_to_storage(m.group(1))
            work = work[: m.start()].strip(" ,–—-")
    work = norm_ws(work)
    # Split name / description / issuer
    m = re.match(r"^(?P<name>[^:–—]{2,80}?)\s*(?::\s+|(?:\s+[–—]\s+|\s+-\s+))(?P<rest>.+)$", work)
    if m:
        award_word = norm_ws(m.group("name")).lower()
        rest_val = m.group("rest").strip()
        generic_awards = {"winner", "runner-up", "runner up", "finalist", "topper", "gold medal", "silver medal", "bronze medal", "gold medalist", "silver medalist", "1st place", "2nd place", "3rd place", "first place", "second place", "third place", "award", "awardee", "recipient", "scholarship", "prize", "medal", "champion"}
        if award_word in generic_awards and re.search(r"[:–—]|\s-\s", rest_val):
            parts_a = re.split(r"\s*[:–—]\s*|\s+-\s+", rest_val, maxsplit=1)
            info["name"] = f"{m.group('name').strip()} – {parts_a[0].strip()}"
            info["description"] = parts_a[1].strip() if len(parts_a) > 1 else rest_val
        else:
            info["name"] = m.group("name").strip()
            info["description"] = rest_val
        desc = info["description"]
        # Issuer after "by X" or "from X" at the end/start
        im = re.search(r"\b(?:by|from|at)\s+([A-Z][A-Za-z0-9&.\- ]{2,50}?)(?:\s*[,;.]|$)", desc)
        if im:
            info["issuer"] = im.group(1).strip()
    else:
        # No separator: name = short prefix, description = full text
        words = work.split()
        info["description"] = work
        info["name"] = " ".join(words[: min(8, len(words))]).strip(" ,;:")[:80]
    desc = info["description"]
    low = desc.lower()
    # Structured optional fields, only from explicit phrases
    rm = re.search(r"(?:resulting in|leading to|which led to|as a result,?|impact(?:ed)?|achieved)\s+([^.;]+)", desc, re.IGNORECASE)
    if rm:
        info["result"] = rm.group(1).strip()
    elif re.search(r"\d", desc):
        # result phrase around metric
        sm = re.search(r"([^.;]*?\b(?:reduced|increased|improved|saved|won|grew|raised|cut|earned|generated)\b[^.;]*)", desc, re.IGNORECASE)
        if sm:
            info["result"] = sm.group(1).strip()
    sc = re.search(r"\b((?:over|more than|about)?\s?\d[\d,.]*\s*\+?\s*(?:k|m|million|thousand)?\s*(?:users|students|participants|teams|people|customers|countries|cities|colleges|schools|projects|members))\b", desc, re.IGNORECASE)
    if sc:
        info["scale"] = sc.group(1).strip()
    tp = re.search(r"\b((?:within|in|over|for)\s+(?:the\s+)?(?:last\s+)?\d+\s*(?:days?|weeks?|months?|years?|hours?))\b", desc, re.IGNORECASE)
    if tp:
        info["time_period"] = tp.group(1).strip()
    mm = re.search(r"\b((?:measured by|based on|judged by|evaluated on|scored)\s+[^.;]+)", desc, re.IGNORECASE)
    if mm:
        info["measurement"] = mm.group(1).strip()
    first_clause = re.split(r"[.;]", desc)[0].strip()
    if first_clause and first_clause.split()[0].lower() in set(CONTRIBUTION_VERBS) | {"won", "secured", "ranked", "received", "awarded", "published", "presented", "completed", "recognized", "recognised", "selected"}:
        info["action"] = " ".join(first_clause.split()[:10]).rstrip(",")
    return info


def extract_achievements(lines: list[str]) -> tuple[list[dict], list[str]]:
    items: list[dict] = []
    skipped: list[str] = []
    nonempty = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        nonempty = True
        if len(line) <= 2:
            continue
        # Sub-heading inside achievements like "Awards" or "Scholarships" — ignore as content
        a = _achievement_from_line(line)
        if a:
            items.append(a)
    if nonempty and not items:
        skipped.append("Achievements: could not clearly identify any achievements. Add them manually.")
    return items, skipped


# ---------------------------------------------------------------------------
# Additional information
# ---------------------------------------------------------------------------

ADDITIONAL_SUBHEADS = [
    ("publications", r"(publications?|papers?|research\s+publications?|journals?)"),
    ("patents", r"patents?"),
    ("languages", r"(languages?|spoken\s+languages?)"),
    ("volunteering", r"(volunteering|volunteer(\s+(experience|work))?|community\s+service|social\s+work)"),
    ("extracurricular", r"(extracurricular(\s+activities)?|extra[-\s]?curricular(\s+activities)?|activities|clubs?|positions?\s+of\s+responsibility|leadership)"),
    ("competitive_programming", r"(competitive\s+programming|programming\s+contests?|coding\s+contests?)"),
    ("other", r"(other(\s+information)?|interests?|hobbies|references?)"),
]


def _additional_item_from_line(line: str, list_name: str) -> dict | None:
    text = strip_bullet(line).strip()
    if not text:
        return None
    info = {"name": "", "description": text[:600], "date": "", "issuer": "", "url": "", "proficiency": "", "_passage": text[:400]}
    urls = _extract_urls(text)
    if urls:
        info["url"] = urls[0] if urls[0].lower().startswith("http") else "https://" + urls[0]
    dates = list(re.finditer(r"\(((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|(?:19|20)\d{2})\)", text, re.IGNORECASE))
    if dates:
        info["date"] = _parse_date_to_storage(dates[0].group(1))
    else:
        m = re.search(r"(?:,|\s[–—]\s|\s-\s)\s*((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|(?:19|20)\d{2})\s*$", text, re.IGNORECASE)
        if m:
            info["date"] = _parse_date_to_storage(m.group(1))
    if list_name == "languages":
        m = re.match(r"^(?P<name>[A-Za-z ]{2,30}?)\s*(?:\((?P<prof>[^)]+)\)|[-–—:]\s*(?P<prof2>[^,;]+))?\s*(?:[,(].*)?$", text)
        if m:
            info["name"] = m.group("name").strip().title()
            info["proficiency"] = (m.group("prof") or m.group("prof2") or "").strip()
        else:
            info["name"] = text[:40]
    else:
        m = re.match(r"^(?P<name>[^:–—]{2,90}?)\s*(?::\s+|(?:\s+[–—]\s+|\s+-\s+))(?P<rest>.+)$", text)
        if m:
            info["name"] = m.group("name").strip()
            info["description"] = m.group("rest").strip()
        else:
            words = text.split()
            info["name"] = " ".join(words[: min(8, len(words))]).strip(" ,;:")[:90]
    return info


def extract_additional(lines: list[str]) -> tuple[dict, list[str]]:
    result: dict = {k: [] for k in ("publications", "patents", "languages", "volunteering", "extracurricular", "competitive_programming", "other")}
    skipped: list[str] = []
    nonempty = False
    current_list = "other"
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        nonempty = True
        # Sub-heading (possibly with inline content, e.g. "Languages: English, Hindi")
        probe = line.strip(" :").lower()
        matched = None
        inline = ""
        if not _is_bullet(line):
            lm = re.match(r"^(?P<label>[A-Za-z ]{2,32})\s*:\s*(?P<inline>.+)$", line)
            if lm:
                lab = lm.group("label").strip().lower()
                for name, pat in ADDITIONAL_SUBHEADS:
                    if re.fullmatch(pat, lab):
                        matched = name
                        inline = lm.group("inline").strip()
                        break
            if matched is None and len(line) <= 45:
                for name, pat in ADDITIONAL_SUBHEADS:
                    if re.fullmatch(pat, probe):
                        matched = name
                        break
        if matched:
            current_list = matched
            if not inline:
                continue
            line = inline
            low_inline = line.lower()
            if current_list == "languages":
                for part in [p.strip() for p in re.split(r",|;|\|", line) if p.strip()]:
                    item = _additional_item_from_line(part, "languages")
                    if item:
                        result["languages"].append(item)
                continue
        if len(line) <= 2:
            continue
        lst = current_list
        low = line.lower()
        if lst == "other":
            if re.search(r"\b(patent|patents)\b", low):
                lst = "patents"
            elif re.search(r"\b(publication|published|journal|conference|paper|ieee|springer|acm)\b", low):
                lst = "publications"
            elif re.search(r"\b(volunteer|ngo|community service|mentor(?:ed|ing)? (?:students|children)|social work)\b", low):
                lst = "volunteering"
            elif re.search(r"\b(codeforces|codechef|leetcode|icpc|hackerrank|competitive programming|hackathon|topcoder)\b", low):
                lst = "competitive_programming"
            elif re.search(r"\b(club|society|committee|fest|captain|team|sports|debate|moot|council|association|chapter)\b", low):
                lst = "extracurricular"
            elif all(norm(w) in NATURAL_LANGUAGES for w in re.split(r"[,;]", low)) and len(re.split(r"[,;]", low)) <= 6 and low.strip(" .") and not re.search(r"\d", low):
                lst = "languages"
        item = _additional_item_from_line(line, lst)
        if item:
            result[lst].append(item)
    if nonempty and not any(result.values()):
        skipped.append("Additional information: could not clearly identify any entries. Add them manually.")
    return result, skipped


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def extract_summary(lines: list[str]) -> str:
    text = " ".join(l.strip() for l in lines if l.strip() and not detect_heading(l))
    text = norm_ws(text)
    text = re.sub(r"^[\u2022\-\*\s]+", "", text)
    if len(text) < 15:
        return ""
    if text.lower() in {"summary", "profile", "objective"}:
        return ""
    return text[:1200]


# ---------------------------------------------------------------------------
# Top-level extraction
# ---------------------------------------------------------------------------

def extract_profile(text: str) -> dict:
    """Heuristically extract structured facts from resume text.

    Returns dict with: personal, experience, projects, education, skills, certifications,
    achievements, additional, skipped_sections.
    """
    text = text or ""
    header_lines, blocks = split_sections(text)
    extracted: dict = {
        "personal": {}, "experience": [], "projects": [], "education": [], "skills": [],
        "certifications": [], "achievements": [],
        "additional": {k: [] for k in ("publications", "patents", "languages", "volunteering", "extracurricular", "competitive_programming", "other")},
        "skipped_sections": [],
    }
    skipped: list[str] = []
    # Personal info uses the whole text as fallback (email at the bottom, etc.)
    header_text_lines = [l for l in header_lines if l.strip()] or [l for l in text.splitlines()[:12] if l.strip()]
    personal = extract_personal(header_text_lines, text)
    extracted["personal"] = personal["personal"]
    extracted["personal"]["_field_passages"] = personal.get("_field_passages", {})

    primary_seen: list[str] = []
    for keys, lines in blocks:
        if not any(l.strip() for l in lines):
            continue
        primary = keys[0]
        # Combined headings: handle the common "Education & Certifications" / "Skills & Certifications" cases
        combos: list[str] = [primary]
        if len(keys) > 1:
            others = [k for k in keys[1:] if k != primary]
            for k in others:
                if {primary, k} <= {"education", "certifications"}:
                    combos.append(k)
                elif {primary, k} <= {"achievements", "certifications"}:
                    combos.append(k)
                elif {primary, k} <= {"skills", "certifications"}:
                    combos.append(k)
                elif {primary, k} <= {"projects", "experience"}:
                    combos.append(k)
                elif {primary, k} <= {"achievements", "additional"}:
                    combos.append(k)
                elif k == "contact":
                    continue
                else:
                    # Unknown combination: note it; body handled as primary
                    skipped.append(f"Combined section '{' & '.join(keys)}' read as '{primary}'")
        primary_seen.append(primary)
        for key in combos:
            if key == "summary":
                s = extract_summary(lines)
                if s and not extracted["personal"].get("summary"):
                    extracted["personal"]["summary"] = s
                    extracted["personal"].setdefault("_field_passages", {})["summary"] = s[:300]
            elif key == "experience":
                items, sk = extract_experience(lines)
                extracted["experience"].extend(items)
                skipped.extend(sk)
            elif key == "projects":
                items, sk = extract_projects(lines)
                extracted["projects"].extend(items)
                skipped.extend(sk)
            elif key == "education":
                items, sk = extract_education(lines)
                extracted["education"].extend(items)
                skipped.extend(sk)
            elif key == "skills":
                skills, langs, sk = extract_skills(lines)
                existing_keys = {canonical_skill(s["name"]) for s in extracted["skills"]}
                for s in skills:
                    if canonical_skill(s["name"]) not in existing_keys:
                        extracted["skills"].append(s)
                if langs:
                    extracted["additional"]["languages"].extend(langs)
                skipped.extend(sk)
            elif key == "certifications":
                items, sk = extract_certifications(lines)
                extracted["certifications"].extend(items)
                skipped.extend(sk)
            elif key == "achievements":
                items, sk = extract_achievements(lines)
                extracted["achievements"].extend(items)
                skipped.extend(sk)
            elif key == "additional":
                add, sk = extract_additional(lines)
                for lst, items in add.items():
                    extracted["additional"][lst].extend(items)
                skipped.extend(sk)
            elif key == "contact":
                # Contact block may hold personal details; already handled via whole-text extraction
                continue

    # If there were no section headings at all, try a minimal fallback: parse whole text as experience/projects if it looks like one
    if not blocks:
        # Try experience extraction on the whole text as a last resort (only clearly dated entries)
        items, sk = extract_experience(text.splitlines())
        if items:
            extracted["experience"].extend(items)
            skipped.extend(sk)
    # Deduplicate skipped notes
    extracted["skipped_sections"] = list(dict.fromkeys([s for s in skipped if s]))
    # Clean internal keys from personal
    extracted["personal"].pop("_field_passages", None)
    return extracted


def extract_profile_with_passages(text: str) -> dict:
    """Same as extract_profile but retains passage info for personal fields."""
    extracted = extract_profile(text)
    header_lines, _blocks = split_sections(text or "")
    header_text_lines = [l for l in header_lines if l.strip()] or [l for l in (text or "").splitlines()[:12] if l.strip()]
    personal = extract_personal(header_text_lines, text or "")
    extracted["personal_passages"] = personal.get("_field_passages", {})
    return extracted


def _extract_degree_field(degree_text: str) -> str:
    """Extract the field of study from a degree description, e.g. B.Tech in Computer Science."""
    d = norm_ws(degree_text)
    m = re.search(r"\b(?:major(?:ed)?\s+in|speciali[sz](?:ation|ing)\s+in|honou?rs?\s+in|concentration\s+in|in)\s+([A-Za-z][A-Za-z&,/ \-]{1,60})$", d, re.IGNORECASE)
    if m:
        cand = m.group(1).strip(" ,-")
        if cand and norm(cand) not in {"technology", "science", "arts", "engineering", "commerce", "business administration"}:
            return cand
    pm = re.search(r"\(([^)]{2,60})\)\s*$", d)
    if pm and not re.search(r"\d", pm.group(1)):
        return pm.group(1).strip()
    return ""
