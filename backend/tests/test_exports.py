from __future__ import annotations

import re
from pathlib import Path

from app.config import settings
from app.services import export as export_service

from helpers import docx_text, pdf_text, register, rich_profile

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

FORBIDDEN_IN_EXPORT = re.compile(
    r"\b(job match|resume quality|quality score|ats check|suggestions?|evidence|comments?|chat|review notes?)\b",
    re.IGNORECASE,
)


def _setup(client, prefix="exp"):
    headers, user = register(client, prefix)
    client.put("/api/profile", headers=headers, json={"data": rich_profile()})
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    return headers, user, resume


def test_pdf_and_docx_exports_contain_resume_text_without_scores_or_metadata(client):
    headers, _, resume = _setup(client, "exp1")
    rid = resume["id"]
    assert resume["template"] == "classic"

    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf"})
    assert r.status_code == 200, r.text
    pdf_rec = r.json()["export"]
    assert pdf_rec["format"] == "pdf"
    assert pdf_rec["template"] == "classic"
    assert pdf_rec["status"] == "ready"
    assert pdf_rec["error"] is None
    assert pdf_rec["filename"] == "Asha_Rao_-_Resume.pdf"
    assert pdf_rec["resume_id"] == rid
    assert pdf_rec["resume_revision"] == resume["revision"]
    assert pdf_rec["download_url"] == f"/api/exports/{pdf_rec['id']}/download"
    ats = pdf_rec["ats_check"]
    assert ats["status"] in {"passed", "warning", "failed"}
    assert isinstance(ats["ats_friendly"], bool)
    assert ats["summary"]
    assert ats["checks"] and all({"id", "label", "status", "detail"} <= set(c) for c in ats["checks"])

    r = client.get(pdf_rec["download_url"], headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    disposition = r.headers.get("content-disposition", "")
    assert "attachment" in disposition and "Asha_Rao_-_Resume.pdf" in disposition
    pdf_bytes = r.content
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) == pdf_rec["size_bytes"]
    text = pdf_text(pdf_bytes)
    for needle in ("Asha Rao", "asha.rao@example.com", "Acme Data", "Beta Labs", "Python", "35%"):
        assert needle in text, needle
    assert not FORBIDDEN_IN_EXPORT.search(text)

    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "docx"})
    assert r.status_code == 200, r.text
    docx_rec = r.json()["export"]
    assert docx_rec["format"] == "docx"
    assert docx_rec["filename"] == "Asha_Rao_-_Resume.docx"
    assert docx_rec["status"] == "ready"
    assert docx_rec["ats_check"]["checks"]
    r = client.get(docx_rec["download_url"], headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(DOCX_MIME)
    docx_bytes = r.content
    assert docx_bytes[:2] == b"PK"
    assert len(docx_bytes) == docx_rec["size_bytes"]
    dtext = docx_text(docx_bytes)
    for needle in ("Asha Rao", "asha.rao@example.com", "Acme Data", "Beta Labs", "Python", "35%"):
        assert needle in dtext, needle
    assert not FORBIDDEN_IN_EXPORT.search(dtext)

    # Edits are reflected in the next export (no stale file content).
    custom = "Custom summary for the export test with eight years of backend delivery."
    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": custom}]})
    assert r.status_code == 200
    edited_revision = r.json()["resume"]["revision"]
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "docx"})
    rec = r.json()["export"]
    assert rec["resume_revision"] == edited_revision
    updated_text = docx_text(client.get(rec["download_url"], headers=headers).content)
    assert custom in updated_text

    # Hidden sections are omitted from the exported file.
    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_section_hidden", "section_id": "sec_certifications", "hidden": True}]})
    assert r.status_code == 200
    assert "Certified Scrum Master" not in r.json()["resume"]["text_preview"]
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf"})
    hidden_pdf_text = pdf_text(client.get(r.json()["export"]["download_url"], headers=headers).content)
    assert "Certified Scrum Master" not in hidden_pdf_text
    assert "Asha Rao" in hidden_pdf_text


def test_export_history_template_override_validation_and_missing_file(client, db):
    headers, user, resume = _setup(client, "exp2")
    rid = resume["id"]
    assert client.get(f"/api/resumes/{rid}/exports", headers=headers).json()["exports"] == []

    r1 = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf"}).json()["export"]
    r2 = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "docx"}).json()["export"]
    r3 = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf", "template": "modern"}).json()["export"]
    assert r3["template"] == "modern"
    assert r1["template"] == "classic"

    history = client.get(f"/api/resumes/{rid}/exports", headers=headers).json()["exports"]
    assert [e["id"] for e in history[:3]] == [r3["id"], r2["id"], r1["id"]]
    assert {e["format"] for e in history} == {"pdf", "docx"}

    # Exporting with another template does not switch the resume template or alter its text.
    after = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    assert after["template"] == "classic"
    assert after["content"] == resume["content"]
    modern_text = pdf_text(client.get(r3["download_url"], headers=headers).content)
    classic_text = pdf_text(client.get(r1["download_url"], headers=headers).content)
    for needle in ("Asha Rao", "Acme Data", "Python"):
        assert needle in modern_text and needle in classic_text

    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "txt"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "export_invalid_format"
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "doc"})
    assert r.status_code == 422
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf", "template": "nope"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "unknown_template"

    assert client.get("/api/exports/exp_missing/download", headers=headers).status_code == 404
    r = client.get("/api/exports/exp_missing/download", headers=headers)
    assert r.json()["detail"]["code"] == "export_not_found"

    stored = Path(settings.data_dir) / "exports" / str(user["id"]) / f"{r1['id']}.pdf"
    assert stored.exists()
    stored.unlink()
    r = client.get(r1["download_url"], headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "export_file_missing"

    # A fresh export still works after a previous file disappeared.
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf"})
    assert r.status_code == 200
    assert client.get(r.json()["export"]["download_url"], headers=headers).status_code == 200


def test_export_failure_is_reported_cleanly(client, monkeypatch):
    headers, _, resume = _setup(client, "expfail")
    rid = resume["id"]

    def boom(*args, **kwargs):
        raise RuntimeError("renderer exploded")

    monkeypatch.setattr(export_service, "render_resume", boom)
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "pdf"})
    assert r.status_code == 500
    assert r.json()["detail"]["code"] == "export_failed"
    assert "could not be created" in r.json()["detail"]["message"]

    history = client.get(f"/api/resumes/{rid}/exports", headers=headers).json()["exports"]
    assert len(history) == 1
    failed = history[0]
    assert failed["status"] == "failed"
    assert failed["error"] and "renderer exploded" in failed["error"]
    assert failed["ats_check"]["status"] == "failed"
    r = client.get(failed["download_url"], headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "export_file_missing"
