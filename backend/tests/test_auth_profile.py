from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from app.config import settings
from app.models import AuditEvent, ExportRecord, GeneratedResume, Profile, Upload, User

from helpers import PASSWORD, docx_from_lines, register, resume_new_lines, rich_profile, unique_email


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_templates_are_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json().get("status") == "ok"

    r = client.get("/api/templates")
    assert r.status_code == 200
    body = r.json()
    ids = [t["id"] for t in body["templates"]]
    assert len(ids) == 7
    assert body["default"] == "classic"
    assert "ats_simple" in ids and "creative" in ids
    creative = next(t for t in body["templates"] if t["id"] == "creative")
    assert creative.get("ats_friendly") is False


def test_protected_endpoints_require_auth(client):
    for method, path in [
        ("get", "/api/profile"),
        ("put", "/api/profile"),
        ("get", "/api/resumes"),
        ("post", "/api/resumes"),
        ("get", "/api/uploads"),
        ("get", "/api/jobs"),
        ("get", "/api/settings"),
        ("get", "/api/auth/me"),
    ]:
        r = getattr(client, method)(path)
        assert r.status_code == 401, (method, path, r.text)
        assert r.json()["detail"]["code"] in {"not_authenticated", "session_expired", "invalid_token"}


def test_register_login_me_and_duplicate_email(client):
    email = unique_email("Auth")
    r = client.post("/api/auth/register", json={"email": email, "password": PASSWORD, "name": "Asha Rao"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == email.lower()
    token = body["access_token"]

    r = client.post("/api/auth/register", json={"email": email.upper(), "password": PASSWORD, "name": "Dup"})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "email_taken"

    r = client.post("/api/auth/login", json={"email": email.upper(), "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["access_token"]

    r = client.post("/api/auth/login", json={"email": email, "password": "wrong-password-1"})
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "invalid_credentials"

    r = client.get("/api/auth/me", headers=_auth(token))
    assert r.status_code == 200
    assert r.json()["user"]["email"] == email.lower()
    assert r.json()["user"]["name"] == "Asha Rao"

    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401

    r = client.post("/api/auth/register", json={"email": "not-an-email", "password": PASSWORD})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "validation_error"

    r = client.post("/api/auth/register", json={"email": unique_email("weak"), "password": "short"})
    assert r.status_code == 422


def test_forgot_reset_password_flow(client):
    email = unique_email("reset")
    r = client.post("/api/auth/register", json={"email": email, "password": PASSWORD, "name": "Reset User"})
    old_token = r.json()["access_token"]

    r = client.post("/api/auth/forgot-password", json={"email": unique_email("unknown")})
    assert r.status_code == 200
    assert r.json().get("reset_token") is None

    r = client.post("/api/auth/forgot-password", json={"email": email})
    assert r.status_code == 200
    reset_token = r.json().get("reset_token")
    assert reset_token

    r = client.post("/api/auth/reset-password", json={"token": "bogus", "new_password": "NewPass!2345"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "invalid_reset_token"

    r = client.post("/api/auth/reset-password", json={"token": reset_token, "new_password": "NewPass!2345"})
    assert r.status_code == 200
    assert r.json().get("access_token")

    r = client.get("/api/auth/me", headers=_auth(old_token))
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "session_expired"

    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": email, "password": "NewPass!2345"})
    assert r.status_code == 200

    r = client.post("/api/auth/reset-password", json={"token": reset_token, "new_password": "Another!2345"})
    assert r.status_code == 400


def test_change_password_and_logout_invalidate_old_tokens(client):
    headers, user = register(client, "pw")
    email = user["email"]

    r = client.post("/api/auth/change-password", headers=headers, json={"current_password": "wrong-one-1", "new_password": "NewPass!2345"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "invalid_current_password"

    r = client.post("/api/auth/change-password", headers=headers, json={"current_password": PASSWORD, "new_password": "NewPass!2345"})
    assert r.status_code == 200
    new_headers = _auth(r.json()["access_token"])
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.get("/api/auth/me", headers=new_headers).status_code == 200

    r = client.post("/api/auth/logout", headers=new_headers)
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=new_headers).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": "NewPass!2345"}).status_code == 200


def test_expired_jwt_is_rejected(client):
    headers, user = register(client, "exp")
    payload = {
        "sub": user["id"],
        "ver": user.get("token_version", 1),
        "iat": datetime.now(timezone.utc) - timedelta(hours=2),
        "exp": datetime.now(timezone.utc) - timedelta(hours=1),
    }
    expired = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    r = client.get("/api/auth/me", headers=_auth(expired))
    assert r.status_code == 401


def test_profile_empty_state_and_update(client):
    headers, _ = register(client, "prof")

    r = client.get("/api/profile", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["has_usable_content"] is False
    assert body["revision"] == 0
    assert body["stats"]["experience"] == 0
    assert body.get("starter_example") is not None
    assert body.get("uploads_count") == 0

    data = rich_profile()
    saved = client.put("/api/profile", headers=headers, json={"data": data})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["has_usable_content"] is True
    assert body["revision"] == 1
    assert body["stats"]["experience"] == 2
    assert body["stats"]["projects"] == 3
    assert body["stats"]["skills"] == 7
    assert body.get("starter_example") is None

    r = client.post("/api/profile/confirm-words", headers=headers, json={"words": ["Kafka", "Python", "Kafka"]})
    assert r.status_code == 200
    assert sorted(r.json()["profile"]["confirmed_words"]) == ["Kafka", "Python"]


def test_resume_and_upload_data_isolated_between_accounts(client):
    headers_a, _ = register(client, "owner")
    headers_b, _ = register(client, "other")
    client.put("/api/profile", headers=headers_a, json={"data": rich_profile()})

    r = client.post("/api/resumes", headers=headers_a, json={})
    assert r.status_code == 201
    rid = r.json()["resume"]["id"]

    files = [("files", ("resume.docx", docx_from_lines(resume_new_lines()), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))]
    r = client.post("/api/uploads", headers=headers_a, files=files)
    assert r.status_code == 200, r.text
    uid = r.json()["uploads"][0]["id"]

    r = client.post("/api/jobs/analyze", headers=headers_a, json={"text": "We need a Python engineer with Kafka experience. " * 4})
    assert r.status_code == 200
    jid = r.json()["job"]["id"]

    r = client.post(f"/api/resumes/{rid}/export", headers=headers_a, json={"format": "pdf"})
    assert r.status_code == 200
    eid = r.json()["export"]["id"]

    assert client.get(f"/api/resumes/{rid}", headers=headers_b).status_code == 404
    assert client.get(f"/api/resumes/{rid}/scores", headers=headers_b).status_code == 404
    assert client.patch(f"/api/resumes/{rid}", headers=headers_b, json={"display_name": "Mine now"}).status_code == 404
    assert client.post(f"/api/resumes/{rid}/chat", headers=headers_b, json={"message": "help"}).status_code == 404
    assert client.post(f"/api/resumes/{rid}/export", headers=headers_b, json={"format": "pdf"}).status_code == 404
    assert client.delete(f"/api/resumes/{rid}", headers=headers_b).status_code == 404
    assert client.get(f"/api/uploads/{uid}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/uploads/{uid}", headers=headers_b).status_code == 404
    assert client.get(f"/api/jobs/{jid}", headers=headers_b).status_code == 404
    assert client.get(f"/api/exports/{eid}/download", headers=headers_b).status_code == 404
    assert client.get(f"/api/resumes/{rid}/exports", headers=headers_b).status_code == 404

    assert client.get("/api/resumes", headers=headers_b).json()["resumes"] == []
    assert client.get("/api/uploads", headers=headers_b).json()["uploads"] == []
    assert client.get("/api/jobs", headers=headers_b).json()["jobs"] == []

    # second user's profile is untouched
    assert client.get("/api/profile", headers=headers_b).json()["has_usable_content"] is False


def test_settings_and_account_deletion(client, db):
    headers, user = register(client, "del")
    email = user["email"]
    client.put("/api/profile", headers=headers, json={"data": rich_profile()})

    r = client.get("/api/settings", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["account"]["email"] == email
    assert body["preferences"] == {}
    assert body["privacy"]["llm_enabled"] is False
    assert body["privacy"]["background_imports"] is False

    r = client.put("/api/settings", headers=headers, json={"preferences": {"theme": "dark"}})
    assert r.status_code == 200
    r = client.get("/api/settings", headers=headers)
    assert r.json()["preferences"]["theme"] == "dark"

    r = client.post("/api/resumes", headers=headers, json={})
    assert r.status_code == 201
    rid = r.json()["resume"]["id"]
    r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": "docx"})
    assert r.status_code == 200
    export_path = r.json()["export"]["file_path"] if "file_path" in r.json()["export"] else None

    files = [("files", ("resume.docx", docx_from_lines(resume_new_lines()), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))]
    assert client.post("/api/uploads", headers=headers, files=files).status_code == 200

    r = client.post("/api/settings/delete-account", headers=headers, json={"password": "wrong-pass-1"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "invalid_password"

    r = client.post("/api/settings/delete-account", headers=headers, json={"password": PASSWORD})
    assert r.status_code == 200, r.text

    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401

    db.expire_all()
    assert db.scalars(select(User).where(User.email == email)).first() is None
    rows = db.scalars(select(Profile).where(Profile.user_id.in_([user["id"]]))).all()
    assert rows == []
    assert db.scalars(select(GeneratedResume).where(GeneratedResume.user_id == user["id"])).all() == []
    assert db.scalars(select(Upload).where(Upload.user_id == user["id"])).all() == []
    assert db.scalars(select(ExportRecord).where(ExportRecord.user_id == user["id"])).all() == []
    assert db.scalars(select(AuditEvent).where(AuditEvent.user_id == user["id"])).all() == []

    from pathlib import Path

    base = Path(settings.data_dir)
    assert not (base / "uploads" / str(user["id"])).exists()
    assert not (base / "exports" / str(user["id"])).exists()
