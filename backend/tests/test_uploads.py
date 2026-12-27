from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.database import SessionLocal
from app.models import Upload, User
from app.services import upload_service

from helpers import (
    docx_from_lines,
    pdf_from_lines,
    register,
    resume_new_lines,
    resume_old_lines,
    rich_profile,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _file(name: str, data: bytes, mime: str = DOCX_MIME):
    return ("files", (name, data, mime))


def test_upload_docx_merges_into_profile(client):
    headers, _ = register(client, "up1")
    r = client.post("/api/uploads", headers=headers, files=[_file("resume.docx", docx_from_lines(resume_new_lines()))])
    assert r.status_code == 200, r.text
    body = r.json()
    up = body["uploads"][0]
    assert up["status"] == "complete"
    assert up["format"] == "docx"
    assert up["upload_order"] == 1
    assert up["is_readable"] is True
    summary = up["import_summary"]
    assert summary["added"] > 0
    assert body["profile_revision"] == 1
    assert body["import_status"]["has_usable_content"] is True

    r = client.get("/api/profile", headers=headers)
    profile = r.json()["profile"]
    assert profile["personal"]["name"] == "Jane New"
    assert profile["personal"]["email"] == "jane.new@example.com"
    assert profile["personal"]["phone"] == "+1 555 010 2222"
    companies = [e["company"] for e in profile["experience"]]
    assert "New Co" in companies
    skills = {s["name"] for s in profile["skills"]}
    assert {"Python", "Kafka", "Go"} <= skills
    assert any(e["institution"] == "New University" for e in profile["education"])

    r = client.get("/api/uploads", headers=headers)
    assert len(r.json()["uploads"]) == 1

    r = client.get(f"/api/uploads/{up['id']}?include_text=true", headers=headers)
    assert r.status_code == 200
    detail = r.json()["upload"]
    assert detail["extracted_text"] and "New Co" in detail["extracted_text"]

    r = client.get(f"/api/uploads/{up['id']}?include_text=false", headers=headers)
    assert r.status_code == 200
    assert "extracted_text" not in r.json()["upload"]


def test_pdf_upload_parses(client):
    headers, _ = register(client, "pdf1")
    data = pdf_from_lines(resume_new_lines())
    r = client.post(
        "/api/uploads",
        headers=headers,
        files=[_file("resume.pdf", data, "application/pdf")],
    )
    assert r.status_code == 200, r.text
    up = r.json()["uploads"][0]
    assert up["format"] == "pdf"
    assert up["status"] == "complete", up
    profile = client.get("/api/profile", headers=headers).json()["profile"]
    assert profile["personal"]["name"] == "Jane New"
    skills = {s["name"].lower() for s in profile["skills"]}
    assert "python" in skills


def test_out_of_order_uploads_keep_newest_facts(client, monkeypatch):
    headers, user = register(client, "ooo")
    monkeypatch.setattr(upload_service, "schedule_upload", lambda upload_id: None)

    r = client.post("/api/uploads", headers=headers, files=[_file("resume.docx", docx_from_lines(resume_old_lines()))])
    assert r.status_code == 200, r.text
    old_id = r.json()["uploads"][0]["id"]
    assert r.json()["uploads"][0]["status"] == "queued"

    r = client.post("/api/uploads", headers=headers, files=[_file("resume.docx", docx_from_lines(resume_new_lines()))])
    assert r.status_code == 200, r.text
    new_id = r.json()["uploads"][0]["id"]

    listing = client.get("/api/uploads", headers=headers).json()["uploads"]
    by_id = {u["id"]: u for u in listing}
    assert by_id[old_id]["upload_order"] == 1
    assert by_id[new_id]["upload_order"] == 2

    upload_service.process_upload_job(new_id)
    upload_service.process_upload_job(old_id)

    listing = {u["id"]: u for u in client.get("/api/uploads", headers=headers).json()["uploads"]}
    assert listing[old_id]["status"] == "complete"
    assert listing[new_id]["status"] == "complete"
    assert listing[new_id]["upload_order"] > listing[old_id]["upload_order"]

    body = client.get("/api/profile", headers=headers).json()
    profile = body["profile"]
    # Newer upload wins conflicting scalar fields even though the older file finished last.
    assert profile["personal"]["name"] == "Jane New"
    assert profile["personal"]["email"] == "jane.new@example.com"
    assert profile["personal"]["phone"] == "+1 555 010 2222"
    assert "five years" in profile["personal"]["summary"]
    # Non-conflicting entries from the older resume are still merged in.
    companies = {e["company"] for e in profile["experience"]}
    assert {"New Co", "Old Co"} <= companies
    skills = {s["name"].lower() for s in profile["skills"]}
    assert {"python", "kafka", "go", "sqlite", "excel"} <= skills
    institutions = {e["institution"] for e in profile["education"]}
    assert {"New University", "Old University"} <= institutions
    assert body["revision"] == 2


def test_unreadable_and_corrupt_uploads_do_not_change_profile(client):
    headers, _ = register(client, "badup")
    blank = docx_from_lines(["   ", ""])
    r = client.post("/api/uploads", headers=headers, files=[_file("blank.docx", blank)])
    assert r.status_code == 200, r.text
    blank_up = r.json()["uploads"][0]
    assert blank_up["status"] in {"unreadable", "failed"}
    assert blank_up["error"]
    assert r.json()["profile_revision"] == 0

    r = client.post("/api/uploads", headers=headers, files=[_file("broken.pdf", b"%PDF-1.4 broken bytes", "application/pdf")])
    assert r.status_code == 200, r.text
    broken_up = r.json()["uploads"][0]
    assert broken_up["status"] in {"unreadable", "failed"}
    assert r.json()["profile_revision"] == 0

    body = client.get("/api/profile", headers=headers).json()
    assert body["has_usable_content"] is False
    assert body["stats"]["experience"] == 0

    r = client.post(f"/api/uploads/{blank_up['id']}/retry", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["upload"]["status"] in {"unreadable", "failed"}

    r = client.post(f"/api/uploads/{broken_up['id']}/retry", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["upload"]["status"] in {"unreadable", "failed"}
    assert client.get("/api/profile", headers=headers).json()["revision"] == 0


def test_invalid_upload_requests_are_rejected(client, monkeypatch):
    headers, _ = register(client, "invalidup")
    r = client.post("/api/uploads", headers=headers, files=[_file("resume.txt", b"plain text", "text/plain")])
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "upload_invalid"

    r = client.post("/api/uploads", headers=headers, files=[_file("empty.docx", b"")])
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "upload_invalid"

    files = [_file(f"resume{i}.docx", docx_from_lines(resume_new_lines())) for i in range(settings.max_batch_files + 1)]
    r = client.post("/api/uploads", headers=headers, files=files)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "too_many_files"

    assert client.get("/api/uploads", headers=headers).json()["uploads"] == []


def test_retry_of_completed_upload_returns_422(client):
    headers, _ = register(client, "retrydone")
    r = client.post("/api/uploads", headers=headers, files=[_file("resume.docx", docx_from_lines(resume_new_lines()))])
    uid = r.json()["uploads"][0]["id"]
    r = client.post(f"/api/uploads/{uid}/retry", headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "upload_retry_invalid"


def test_upload_copy_creates_draft_without_touching_profile(client):
    headers, _ = register(client, "copyup")
    r = client.post("/api/uploads", headers=headers, files=[_file("resume.docx", docx_from_lines(resume_new_lines()))])
    up = r.json()["uploads"][0]
    revision_before = client.get("/api/profile", headers=headers).json()["revision"]

    r = client.post(f"/api/uploads/{up['id']}/copy", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    resume = body["resume"]
    assert resume["kind"] == "upload_copy"
    assert resume["source_upload_id"] == up["id"]
    assert resume["content"]["sections"]
    assert resume["content"]["contact"].get("name") == "Jane New"
    entries = [e for sec in resume["content"]["sections"] for e in (sec.get("entries") or [])]
    assert any(e.get("company") == "New Co" for e in entries)
    assert any(e.get("institution") == "New University" for e in entries)

    profile_after = client.get("/api/profile", headers=headers).json()
    assert profile_after["revision"] == revision_before
    assert len(client.get("/api/uploads", headers=headers).json()["uploads"]) == 1
    assert "quality" in body["scores"] and body["scores"]["quality"] is not None

    r = client.get(f"/api/resumes/{resume['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["resume"]["kind"] == "upload_copy"


def test_delete_upload_removes_record_and_file(client, db):
    headers, user = register(client, "delup")
    r = client.post("/api/uploads", headers=headers, files=[_file("resume.docx", docx_from_lines(resume_new_lines()))])
    up = r.json()["uploads"][0]
    stored = Path(up["id"] and next(u.stored_path for u in db.query(Upload).filter(Upload.id == up["id"])))
    assert stored.exists()

    r = client.delete(f"/api/uploads/{up['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert client.get(f"/api/uploads/{up['id']}", headers=headers).status_code == 404
    assert client.delete(f"/api/uploads/{up['id']}", headers=headers).status_code == 404
    db.expire_all()
    assert not stored.exists()
    assert db.get(Upload, up["id"]) is None
    profile = client.get("/api/profile", headers=headers).json()
    assert profile["uploads_count"] == 0
