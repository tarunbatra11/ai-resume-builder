from __future__ import annotations

import io
import uuid

from app.services.profile_store import (
    empty_profile,
    new_achievement,
    new_certification,
    new_education,
    new_experience,
    new_project,
    new_skill,
)

PASSWORD = "Str0ngPass!23"


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


def register(client, prefix: str = "user", name: str = "Test User"):
    email = unique_email(prefix)
    r = client.post("/api/auth/register", json={"email": email, "password": PASSWORD, "name": name})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def put_profile(client, headers, data: dict) -> dict:
    r = client.put("/api/profile", headers=headers, json={"data": data})
    assert r.status_code == 200, r.text
    return r.json()


def rich_profile(
    *,
    name: str = "Asha Rao",
    email: str = "asha.rao@example.com",
    phone: str = "+91 98765 43210",
    location: str = "Bengaluru",
    include_education: bool = True,
    include_certification: bool = True,
    skills: list[str] | None = None,
    include_log_analyzer: bool = False,
    summary: str | None = None,
) -> dict:
    """A complete profile with no SQL / Docker / Kubernetes / Terraform / AWS mentions."""
    p = empty_profile()
    p["personal"].update({
        "name": name,
        "email": email,
        "phone": phone,
        "location": location,
        "linkedin": "https://www.linkedin.com/in/asharao",
        "headline": "Senior Backend Engineer",
        "summary": summary if summary is not None else (
            "Backend engineer with 5 years of experience building reliable data platforms in Python, Kafka and Go. "
            "Reduced pipeline latency by 35% and mentored junior engineers on testing practices."
        ),
    })
    e1 = new_experience(company="Acme Data", title="Senior Software Engineer", start_date="2022-01", current=True, location="Bengaluru")
    e1["responsibilities"] = [
        "Built Python and Kafka ingestion services processing 2 million events per day",
        "Led migration of batch jobs to Go consumers with automated checks",
        "Mentored two junior engineers on testing and code review practices",
        "Cut pipeline latency by 35% through partitioning and caching",
        "Owned on-call rotation and incident reviews for the ingestion platform",
        "Documented deployment runbooks for the ingestion stack",
    ]
    e1["business_impact"] = ["Cut pipeline latency by 35%"]
    e1["tools"] = ["Python", "Kafka", "Go"]
    p["experience"].append(e1)
    e2 = new_experience(company="Beta Labs", title="Software Engineer", start_date="2020-06", end_date="2022-12", location="Pune")
    e2["responsibilities"] = [
        "Developed internal reporting tools in Python used by 200 staff",
        "Automated nightly imports with validation and retry logic",
        "Wrote onboarding documentation and trained two new hires",
    ]
    e2["tools"] = ["Python"]
    p["experience"].append(e2)

    p["projects"].append(new_project(
        name="Portfolio Site", start_date="2024-01", current=True,
        description="Built a personal portfolio with Next.js and TypeScript",
        results="Lighthouse score of 98", tools=["TypeScript", "Next.js"],
    ))
    p["projects"].append(new_project(
        name="Expense Tracker", start_date="2023-03", end_date="2023-06",
        description="Created a Python script that summarizes monthly spending by category",
        contribution="Automated receipt parsing from CSV files", tools=["Python"],
    ))
    p["projects"].append(new_project(
        name="Kafka Streams Lab", start_date="2022-04", end_date="2022-09",
        description="Implemented a Kafka Streams prototype for real-time order aggregation with Go consumers",
        results="Processed 50,000 test messages per minute", tools=["Kafka", "Go"],
    ))
    if include_log_analyzer:
        p["projects"].append(new_project(
            name="Log Analyzer", start_date="2021-10", end_date="2022-01",
            description="Built a Python command line tool that parses web server logs and flags error spikes",
            results="Analyzed 1 million log lines in under 10 seconds", tools=["Python"],
        ))

    if include_education:
        p["education"].append(new_education(
            institution="State University", degree="B.Tech", field="Computer Science",
            start_date="2016-08", end_date="2020-05", location="Bengaluru",
        ))
    if include_certification:
        p["certifications"].append(new_certification(
            name="Certified Scrum Master", issuer="Scrum Alliance", issue_date="2023-04",
        ))
    names = skills if skills is not None else ["Python", "Kafka", "Go", "TypeScript", "JavaScript", "Git", "Linux"]
    for s in names:
        p["skills"].append(new_skill(name=s))
    p["achievements"].append(new_achievement(
        name="Hackathon winner", description="Won first place at a regional data engineering hackathon among 40 teams",
        result="First place", date="2022-11",
    ))
    return p


def docx_from_lines(lines: list[str]) -> bytes:
    from docx import Document

    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def pdf_from_lines(lines: list[str]) -> bytes:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:  # pragma: no cover
        import fitz  # type: ignore

    doc = fitz.open()
    page = doc.new_page()
    rect = fitz.Rect(40, 40, 555, 800)
    page.insert_textbox(rect, "\n".join(lines), fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def upload_lines(
    *,
    name: str,
    email: str,
    phone: str,
    summary: str,
    company: str,
    title: str,
    dates: str,
    bullets: list[str],
    skills: list[str],
    degree: str,
    institution: str,
    edu_dates: str,
) -> list[str]:
    lines = [name, email, phone, "Bengaluru", "", "Professional Summary", summary, "", "Work Experience", title, company, dates]
    lines.extend(f"- {b}" for b in bullets)
    lines.extend(["", "Skills", ", ".join(skills), "", "Education", degree, institution, edu_dates])
    return lines


def resume_old_lines() -> list[str]:
    return upload_lines(
        name="Jane Old", email="jane.old@example.com", phone="+1 555 010 1111",
        summary="Data analyst with three years of experience reporting sales results in Python.",
        company="Old Co", title="Data Analyst", dates="Jan 2019 - Dec 2020",
        bullets=[
            "Built Python reports for sales operations",
            "Automated weekly data cleanup with scripts",
            "Presented findings to regional managers",
        ],
        skills=["Python", "SQLite", "Excel"],
        degree="B.Sc in Statistics", institution="Old University", edu_dates="2015 - 2018",
    )


def resume_new_lines() -> list[str]:
    return upload_lines(
        name="Jane New", email="jane.new@example.com", phone="+1 555 010 2222",
        summary="Backend engineer with five years of experience building Python services.",
        company="New Co", title="Software Engineer", dates="Jan 2021 - Present",
        bullets=[
            "Built Python ingestion services processing 2 million events per day",
            "Reduced latency by 30% with caching",
            "Mentored two junior engineers on testing practices",
        ],
        skills=["Python", "Kafka", "Go"],
        degree="B.Tech in Computer Science", institution="New University", edu_dates="2016 - 2020",
    )


JOB_TEXT_BACKEND = """Senior Backend Engineer
Acme Cloud Technologies

About the role
We are looking for a Senior Backend Engineer to build reliable data services for our platform team.

Requirements
- Strong experience with Python
- Hands-on experience with Kafka
- Experience with Go
- Experience with Terraform
- Experience with SQL
- Experience with AWS
- Valid driver's license

Responsibilities
- Build and maintain streaming data pipelines
- Mentor junior engineers on testing practices

What we offer
- Competitive salary and benefits
"""


def make_requirements(specs: list[tuple[str, str, list[str]]]) -> list[dict]:
    """specs: (label, priority, any_of canonical skills)"""
    out = []
    for i, (label, priority, any_of) in enumerate(specs):
        out.append({
            "id": f"req_test_{i}_{uuid.uuid4().hex[:6]}",
            "text": label,
            "display": label,
            "priority": priority,
            "category": "skill",
            "any_of": list(any_of),
            "all_of": [],
            "terms": {},
            "qualifiers": [],
            "keywords": [],
            "excluded": False,
            "order": i,
        })
    return out


def create_job(client, headers, requirements: list[dict] | None = None, *, title: str = "Backend Engineer", employer: str = "Acme Corp", raw_text: str | None = None) -> dict:
    r = client.post("/api/jobs/analyze", headers=headers, json={"text": raw_text or JOB_TEXT_BACKEND, "title": title, "employer": employer})
    assert r.status_code == 200, r.text
    job = r.json()["job"]
    if requirements is not None:
        r = client.put(f"/api/jobs/{job['id']}/requirements", headers=headers, json={"requirements": requirements})
        assert r.status_code == 200, r.text
        job = r.json()["job"]
    return job


def create_resume(client, headers, **payload) -> dict:
    r = client.post("/api/resumes", headers=headers, json=payload)
    assert r.status_code in (200, 201), r.text
    return r.json()


def chat(client, headers, resume_id: str, message: str) -> dict:
    r = client.post(f"/api/resumes/{resume_id}/chat", headers=headers, json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def decide(client, headers, resume_id: str, edit_ids=None, accept: bool = True) -> dict:
    body: dict = {"accept": accept}
    if edit_ids is not None:
        body["edit_ids"] = edit_ids
    r = client.post(f"/api/resumes/{resume_id}/chat/proposals/decide", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def sections_by_id(content: dict) -> dict:
    return {s["id"]: s for s in content.get("sections", [])}


def visible_project_names(content: dict) -> list[str]:
    sec = sections_by_id(content).get("sec_projects") or {}
    return [e.get("name") for e in sec.get("entries") or [] if not e.get("hidden")]


def pdf_text(data: bytes) -> str:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:  # pragma: no cover
        import fitz  # type: ignore

    doc = fitz.open(stream=data, filetype="pdf")
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def docx_text(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)
