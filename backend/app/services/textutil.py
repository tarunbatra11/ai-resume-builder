from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timezone

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}
MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def norm(s: str | None) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", s).strip().lower()


def norm_key(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", norm(s))


def tokens(s: str | None) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9+#]+", norm(s)) if t]


STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "at", "by", "from", "as", "is",
    "are", "was", "were", "be", "been", "being", "this", "that", "these", "those", "it", "its", "we", "our",
    "you", "your", "they", "their", "i", "my", "me", "will", "would", "can", "could", "should", "have", "has",
    "had", "do", "does", "did", "using", "use", "used", "strong", "ability", "able", "etc", "plus", "well",
    "into", "across", "about", "than", "then", "so", "such", "including", "include", "includes", "e.g", "eg",
}


def content_words(s: str | None) -> list[str]:
    return [t for t in tokens(s) if t not in STOPWORDS and len(t) > 1]


def word_in(text: str, term: str) -> bool:
    """Case/whitespace-insensitive word-boundary match for a term or alias."""
    if not text or not term:
        return False
    t = norm(text)
    needle = norm(term)
    if not needle:
        return False
    if re.fullmatch(r"[a-z0-9 ]+", needle):
        pattern = r"(?<![a-z0-9])" + re.escape(needle).replace(r"\ ", r"[\s\-_/]+") + r"(?![a-z0-9])"
        if re.search(pattern, t):
            return True
        # Singular/plural tolerance for plain words (not acronyms ending in s)
        if needle.endswith("s") and len(needle) > 4 and not needle.endswith("ss"):
            return word_in(text, needle[:-1])
        if not needle.endswith("s") and len(needle) > 3:
            pattern_pl = r"(?<![a-z0-9])" + re.escape(needle + "s") + r"(?![a-z0-9])"
            if re.search(pattern_pl, t):
                return True
        return False
    return needle in t


def norm_ws(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def clean_bullet(text: str) -> str:
    """Light, meaning-preserving cleanup of a user-supplied sentence for use as a resume bullet."""
    t = norm_ws(text)
    t = re.sub(r"^[\u2022\u2023\u25CF\u25AA\u25E6\u2043\u2219\-\*\u2013\u2014\u00b7>]+\s*", "", t)
    t = re.sub(r"^(?:[-*•]\s*)+", "", t)
    t = re.sub(r"^(?:i|we)\s+(?=(?:am|was|have|had|led|built|created|designed|developed|managed|implemented|launched|improved|reduced|increased|owned|drove|delivered|worked|collaborated|migrated|automated|architected|mentored|spearheaded|initiated|established|optimized|streamlined|analyzed|researched|contributed|participated|helped|assisted|wrote|tested|deployed|maintained|supported|coordinated|organized|founded|grew|saved|cut|generated|raised|won|achieved|completed|published|presented|taught|trained|volunteered|served|handled|ran|set|started)\b)", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^my\s+", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    t = t.strip().rstrip(";,").strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def sentence_case(s: str) -> str:
    s = norm_ws(s)
    if not s:
        return s
    return s[0].upper() + s[1:]


def title_case(s: str) -> str:
    small = {"and", "or", "of", "in", "at", "for", "to", "the", "a", "an", "with", "by", "on"}
    words = norm_ws(s).split(" ")
    out = []
    for i, w in enumerate(words):
        if w.isupper() and len(w) > 1:
            out.append(w)
        elif i > 0 and w.lower() in small:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

DATE_TOKEN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"\.?\s*,?\s*\d{2,4}|\d{1,2}[/-]\d{2,4}|\d{4}-\d{1,2}|\d{4}"
)
DATE_RANGE_RE = re.compile(
    rf"(?P<start>{DATE_TOKEN})\s*(?:-|\u2013|\u2014|\u2212|to|until|through|thru)\s*(?P<end>present|current|now|ongoing|today|{DATE_TOKEN})",
    re.IGNORECASE,
)
SINGLE_DATE_RE = re.compile(DATE_TOKEN, re.IGNORECASE)


def parse_single_date(value: str | None) -> tuple[int, int | None] | None:
    if not value:
        return None
    v = norm_ws(value).lower().strip(".")
    if not v or v in {"present", "current", "now", "ongoing", "today"}:
        return None
    m = re.fullmatch(r"([a-z]+)\.?\s*,?\s*(\d{2,4})", v)
    if m and m.group(1) in MONTHS:
        y = int(m.group(2))
        if y < 100:
            y += 2000 if y < 50 else 1900
        return y, MONTHS[m.group(1)]
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", v)
    if m:
        mo = int(m.group(2))
        if 1 <= mo <= 12:
            return int(m.group(1)), mo
    m = re.fullmatch(r"(\d{1,2})[/-](\d{2,4})", v)
    if m:
        mo = int(m.group(1))
        y = int(m.group(2))
        if y < 100:
            y += 2000 if y < 50 else 1900
        if 1 <= mo <= 12:
            return y, mo
    m = re.fullmatch(r"(\d{4})", v)
    if m:
        return int(m.group(1)), None
    return None


def is_current_word(value: str | None) -> bool:
    return norm_ws(value or "").lower().strip(".") in {"present", "current", "now", "ongoing", "today"}


def to_month_index(ym: tuple[int, int | None], *, end: bool = False) -> int:
    y, m = ym
    if m is None:
        m = 12 if end else 1
    return y * 12 + (m - 1)


def from_month_index(idx: int) -> tuple[int, int]:
    return idx // 12, idx % 12 + 1


def months_between(ym_start: tuple[int, int | None] | str | None, ym_end: tuple[int, int | None] | str | None, *, current: bool = False) -> int | None:
    """Inclusive-ish month span between two dates (min 1 month when both known)."""
    s = parse_single_date(ym_start) if isinstance(ym_start, str) else ym_start
    if not s:
        return None
    e = parse_single_date(ym_end) if isinstance(ym_end, str) else ym_end
    if current or e is None:
        today = date.today()
        e = (today.year, today.month)
    si = to_month_index(s, end=False)
    ei = to_month_index(e, end=True)
    if ei < si:
        return 0
    return ei - si + 1


def union_months(intervals: list[tuple[int, int]]) -> int:
    """Union of inclusive month-index intervals [start, end]."""
    clean = sorted((a, b) for a, b in intervals if b >= a)
    if not clean:
        return 0
    total = 0
    cur_s, cur_e = clean[0]
    for s, e in clean[1:]:
        if s <= cur_e + 1:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s + 1
            cur_s, cur_e = s, e
    total += cur_e - cur_s + 1
    return total


def years_months_label(months: int) -> str:
    y, m = divmod(months, 12)
    parts = []
    if y:
        parts.append(f"{y} year{'s' if y != 1 else ''}")
    if m or not y:
        parts.append(f"{m} month{'s' if m != 1 else ''}")
    return " ".join(parts)


def parse_date_range(text: str | None) -> dict | None:
    """Find the first date range in a piece of text and return normalized pieces."""
    if not text:
        return None
    m = DATE_RANGE_RE.search(text)
    if not m:
        return None
    start_raw = norm_ws(m.group("start"))
    end_raw = norm_ws(m.group("end"))
    start = parse_single_date(start_raw)
    current = is_current_word(end_raw)
    end = None if current else parse_single_date(end_raw)
    if not start:
        return None
    return {
        "start": start,
        "end": end,
        "current": current,
        "start_raw": start_raw,
        "end_raw": end_raw,
        "matched": norm_ws(m.group(0)),
        "span": (m.start(), m.end()),
    }


def format_month_date(ym: tuple[int, int | None] | None) -> str:
    if not ym:
        return ""
    y, m = ym
    if m:
        return f"{MONTH_NAMES[m]} {y}"
    return str(y)


def format_date_range(start: tuple[int, int | None] | None, end: tuple[int, int | None] | None, current: bool = False) -> str:
    if not start and not end and not current:
        return ""
    left = format_month_date(start)
    if current:
        right = "Present"
    else:
        right = format_month_date(end)
    if left and right:
        return f"{left} \u2013 {right}"
    return left or right


# ---------------------------------------------------------------------------
# Similarity / dedupe
# ---------------------------------------------------------------------------

def similarity(a: str | None, b: str | None) -> float:
    ta, tb = set(content_words(a)), set(content_words(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_duplicate_text(a: str | None, b: str | None, threshold: float = 0.82) -> bool:
    na, nb = norm_key(a), norm_key(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    return similarity(a, b) >= threshold


def dedupe_strings(items: list[str], threshold: float = 0.85) -> list[str]:
    out: list[str] = []
    for item in items:
        if not norm_ws(item):
            continue
        if any(is_duplicate_text(item, existing, threshold) for existing in out):
            continue
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Skills canonicalization
# ---------------------------------------------------------------------------

SKILL_ALIASES: dict[str, list[str]] = {
    "python": ["python", "python3"],
    "go": ["go", "golang"],
    "java": ["java"],
    "javascript": ["javascript", "js", "ecmascript"],
    "typescript": ["typescript", "ts"],
    "react": ["react", "react.js", "reactjs"],
    "react native": ["react native", "react-native"],
    "next.js": ["next.js", "nextjs", "next js"],
    "node.js": ["node.js", "nodejs", "node js", "node"],
    "vue": ["vue", "vue.js", "vuejs"],
    "angular": ["angular", "angularjs"],
    "html": ["html", "html5"],
    "css": ["css", "css3", "tailwind", "tailwindcss", "tailwind css", "sass", "scss"],
    "sql": ["sql"],
    "postgresql": ["postgresql", "postgres", "postgres sql", "psql"],
    "mysql": ["mysql", "mariadb"],
    "sqlite": ["sqlite"],
    "mongodb": ["mongodb", "mongo"],
    "redis": ["redis"],
    "elasticsearch": ["elasticsearch", "opensearch"],
    "kafka": ["kafka", "apache kafka"],
    "spark": ["spark", "apache spark", "pyspark"],
    "airflow": ["airflow", "apache airflow"],
    "dbt": ["dbt"],
    "snowflake": ["snowflake"],
    "bigquery": ["bigquery", "big query"],
    "databricks": ["databricks"],
    "hadoop": ["hadoop", "hdfs"],
    "docker": ["docker", "containerization", "containers"],
    "kubernetes": ["kubernetes", "k8s"],
    "terraform": ["terraform"],
    "ansible": ["ansible"],
    "aws": ["aws", "amazon web services"],
    "gcp": ["gcp", "google cloud", "google cloud platform"],
    "azure": ["azure", "microsoft azure"],
    "linux": ["linux", "unix"],
    "git": ["git", "github", "gitlab"],
    "ci/cd": ["ci/cd", "cicd", "ci cd", "continuous integration", "continuous delivery", "jenkins", "github actions"],
    "rest": ["rest", "rest api", "restful", "rest apis", "restful apis"],
    "graphql": ["graphql"],
    "microservices": ["microservices", "microservice architecture"],
    "machine learning": ["machine learning", "ml"],
    "deep learning": ["deep learning", "dl"],
    "nlp": ["nlp", "natural language processing"],
    "llm": ["llm", "llms", "large language models", "large language model"],
    "pytorch": ["pytorch", "torch"],
    "tensorflow": ["tensorflow", "tf"],
    "pandas": ["pandas"],
    "numpy": ["numpy"],
    "data engineering": ["data engineering", "data engineer"],
    "data pipelines": ["data pipelines", "data pipeline", "etl", "elt", "etl pipelines"],
    "agile": ["agile", "scrum", "kanban"],
    "mentoring": ["mentoring", "mentorship", "mentor", "mentored", "mentors"],
    "leadership": ["leadership", "team lead", "tech lead", "leading teams"],
    "communication": ["communication", "communication skills", "verbal and written communication", "written and verbal communication"],
    "problem solving": ["problem solving", "problem-solving", "analytical skills", "analytical thinking", "critical thinking"],
    "teamwork": ["teamwork", "collaboration", "cross-functional collaboration", "cross functional collaboration"],
    "attention to detail": ["attention to detail", "detail oriented", "detail-oriented"],
    "stakeholder management": ["stakeholder management", "stakeholder communication", "stakeholder engagement"],
    "time management": ["time management", "prioritization", "prioritisation"],
    "adaptability": ["adaptability", "flexibility", "fast-paced environment"],
    "presentation": ["presentation skills", "public speaking"],
    "figma": ["figma"],
    "tableau": ["tableau"],
    "power bi": ["power bi", "powerbi"],
    "excel": ["excel", "microsoft excel", "ms excel", "spreadsheets"],
    "django": ["django"],
    "flask": ["flask"],
    "fastapi": ["fastapi", "fast api"],
    "spring": ["spring", "spring boot", "springboot"],
    "c++": ["c++", "cpp"],
    "c#": ["c#", "csharp", "c sharp"],
    "rust": ["rust"],
    "kotlin": ["kotlin"],
    "swift": ["swift", "swiftui"],
    "flutter": ["flutter"],
    "dart": ["dart"],
    "firebase": ["firebase"],
    "supabase": ["supabase"],
    "salesforce": ["salesforce"],
    "jira": ["jira"],
    "devops": ["devops"],
    "system design": ["system design", "distributed systems", "distributed system design"],
    "testing": ["testing", "unit testing", "automated testing", "pytest", "jest", "selenium", "cypress"],
    "product management": ["product management", "product manager"],
    "project management": ["project management", "project manager"],
    "customer success": ["customer success"],
    "seo": ["seo", "search engine optimization"],
    "digital marketing": ["digital marketing"],
    "copywriting": ["copywriting"],
    "accounting": ["accounting"],
    "financial analysis": ["financial analysis", "financial modeling"],
    "healthcare": ["healthcare", "health care"],
    "fintech": ["fintech", "financial technology"],
    "e-commerce": ["e-commerce", "ecommerce", "e commerce"],
    "cybersecurity": ["cybersecurity", "cyber security", "information security", "infosec"],
    "security": ["security"],
    "cloud": ["cloud", "cloud computing"],
    "api design": ["api design", "api development"],
    "database design": ["database design", "data modeling", "data modelling"],
    "etl": ["etl"],
    "statistics": ["statistics", "statistical analysis"],
    "a/b testing": ["a/b testing", "ab testing"],
    "computer vision": ["computer vision"],
    "generative ai": ["generative ai", "genai", "gen ai"],
    "prompt engineering": ["prompt engineering"],
    "langchain": ["langchain"],
    "rag": ["rag", "retrieval augmented generation"],
    "vector databases": ["vector databases", "vector database", "pinecone", "weaviate", "chromadb", "pgvector"],
}

ALIAS_TO_CANONICAL: dict[str, str] = {}
for _canon, _aliases in SKILL_ALIASES.items():
    ALIAS_TO_CANONICAL[norm(_canon)] = _canon
    for _a in _aliases:
        ALIAS_TO_CANONICAL[norm(_a)] = _canon

# canonical -> list of related canonicals that earn partial credit
RELATED_SKILLS: dict[str, list[str]] = {
    "postgresql": ["mysql", "sqlite", "sql"],
    "mysql": ["postgresql", "sqlite", "sql"],
    "sqlite": ["postgresql", "mysql", "sql"],
    "sql": ["postgresql", "mysql", "sqlite"],
    "javascript": ["typescript"],
    "typescript": ["javascript"],
    "react": ["react native"],
    "react native": ["react"],
    "vue": ["angular", "react"],
    "angular": ["vue", "react"],
    "pytorch": ["tensorflow"],
    "tensorflow": ["pytorch"],
    "aws": ["gcp", "azure"],
    "gcp": ["aws", "azure"],
    "azure": ["aws", "gcp"],
    "kafka": ["data pipelines"],
    "spark": ["data pipelines", "pandas"],
    "pandas": ["spark", "numpy"],
    "docker": ["kubernetes"],
    "kubernetes": ["docker"],
    "django": ["flask", "fastapi"],
    "flask": ["django", "fastapi"],
    "fastapi": ["flask", "django"],
    "mysql": ["postgresql", "sql"],
    "llm": ["generative ai", "nlp"],
    "generative ai": ["llm", "machine learning"],
    "machine learning": ["deep learning", "statistics"],
    "deep learning": ["machine learning"],
    "ci/cd": ["devops"],
    "devops": ["ci/cd", "docker", "kubernetes"],
    "data pipelines": ["etl", "kafka", "spark"],
    "etl": ["data pipelines"],
    "leadership": ["mentoring"],
    "mentoring": ["leadership"],
}


def canonical_skill(name: str | None) -> str:
    n = norm(name)
    if not n:
        return ""
    if n in ALIAS_TO_CANONICAL:
        return ALIAS_TO_CANONICAL[n]
    stripped = re.sub(r"\s*\([^)]*\)", "", n).strip()
    if stripped in ALIAS_TO_CANONICAL:
        return ALIAS_TO_CANONICAL[stripped]
    return stripped


def skill_display_name(canonical: str) -> str:
    special = {
        "go": "Go", "javascript": "JavaScript", "typescript": "TypeScript", "node.js": "Node.js",
        "next.js": "Next.js", "react": "React", "react native": "React Native", "html": "HTML", "css": "CSS",
        "sql": "SQL", "postgresql": "PostgreSQL", "mysql": "MySQL", "sqlite": "SQLite", "mongodb": "MongoDB",
        "kafka": "Kafka", "spark": "Spark", "airflow": "Airflow", "dbt": "dbt", "aws": "AWS", "gcp": "GCP",
        "azure": "Azure", "ci/cd": "CI/CD", "rest": "REST APIs", "graphql": "GraphQL", "nlp": "NLP",
        "llm": "LLMs", "pytorch": "PyTorch", "tensorflow": "TensorFlow", "numpy": "NumPy", "power bi": "Power BI",
        "fastapi": "FastAPI", "c++": "C++", "c#": "C#", "devops": "DevOps", "seo": "SEO", "rag": "RAG",
        "etl": "ETL", "data pipelines": "Data Pipelines", "machine learning": "Machine Learning",
        "deep learning": "Deep Learning", "generative ai": "Generative AI", "a/b testing": "A/B Testing",
        "e-commerce": "E-commerce", "microservices": "Microservices", "system design": "System Design",
        "api design": "API Design", "database design": "Database Design", "product management": "Product Management",
        "project management": "Project Management", "customer success": "Customer Success",
        "digital marketing": "Digital Marketing", "financial analysis": "Financial Analysis",
        "vector databases": "Vector Databases", "prompt engineering": "Prompt Engineering",
        "computer vision": "Computer Vision", "statistics": "Statistics", "testing": "Testing",
    }
    if canonical in special:
        return special[canonical]
    return " ".join(w.capitalize() if w not in {"and", "or", "of", "in", "for"} else w for w in canonical.split())


def aliases_for(canonical: str) -> list[str]:
    canon = canonical_skill(canonical)
    aliases = list(SKILL_ALIASES.get(canon, []))
    if canon and canon not in aliases:
        aliases.insert(0, canon)
    return aliases


def find_skills_in_text(text: str | None) -> list[tuple[str, str]]:
    """Return [(canonical, matched_alias)] for every known skill mentioned in text."""
    if not text:
        return []
    t = norm(text)
    found: dict[str, str] = {}
    # Aliases that are common English words only count when capitalised in the source
    # (e.g. "Go", "Swift", "Spring", "Rust", "Excel", "Cloud") so normal prose is not misread as skills.
    case_sensitive_aliases = {
        "go", "golang", "swift", "spring", "rust", "dart", "excel", "cloud", "node", "angularjs", "express",
        "security", "testing", "statistics", "communication", "leadership", "mentoring", "torch",
    }
    # Very short ambiguous abbreviations are ignored entirely.
    ignored_aliases = {"ts", "js", "ml", "dl", "tf", "r", "ts", "tf"}
    pairs = sorted(ALIAS_TO_CANONICAL.items(), key=lambda kv: -len(kv[0]))
    for alias, canon in pairs:
        if len(alias) < 2 or alias in ignored_aliases:
            continue
        if alias in case_sensitive_aliases:
            cap = alias[0].upper() + alias[1:]
            pattern = r"(?<![A-Za-z0-9])" + re.escape(cap).replace(r"\ ", r"[\s\-_/]+") + r"(?![A-Za-z0-9])"
            if not re.search(pattern, text):
                continue
        else:
            pattern = r"(?<![a-z0-9])" + re.escape(alias).replace(r"\ ", r"[\s\-_/]+") + r"(?![a-z0-9])"
            if not re.search(pattern, t):
                continue
        if canon not in found:
            found[canon] = alias
    return [(c, a) for c, a in found.items()]


def expand_skill_group_for_storage(skill: str) -> str:
    return canonical_skill(skill) or norm_ws(skill)
