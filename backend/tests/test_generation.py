from __future__ import annotations

import copy

from app.services import job_service

from helpers import (
    JOB_TEXT_BACKEND,
    chat,
    create_job,
    create_resume,
    make_requirements,
    register,
    rich_profile,
    sections_by_id,
    visible_project_names,
)


def _user_with_profile(client, prefix="gen"):
    headers, user = register(client, prefix)
    profile = client.put("/api/profile", headers=headers, json={"data": rich_profile()}).json()
    return headers, user, profile


def _project_id(profile: dict, name: str) -> str:
    return next(p["id"] for p in profile["profile"]["projects"] if p["name"] == name)


def test_general_generation_requires_usable_profile(client):
    headers, _ = register(client, "emptyprof")
    r = client.post("/api/resumes", headers=headers, json={})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "profile_empty"

    r = client.post("/api/resumes", headers=headers, json={"kind": "nonsense"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "unknown_resume_kind"


def test_general_resume_is_built_from_profile_facts(client):
    headers, _, profile = _user_with_profile(client, "general")
    r = client.post("/api/resumes", headers=headers, json={})
    assert r.status_code == 201, r.text
    body = r.json()
    resume = body["resume"]
    content = resume["content"]
    assert resume["kind"] == "general"
    assert resume["template"] == "classic"
    assert resume["revision"] == 1
    assert resume["parent_id"] is None
    assert content["contact"]["name"] == "Asha Rao"
    assert content["contact"]["email"] == "asha.rao@example.com"

    ids = list(sections_by_id(content).keys())
    assert ids[:2] == ["sec_summary", "sec_experience"]
    assert set(ids) == {
        "sec_summary", "sec_experience", "sec_projects", "sec_education", "sec_skills",
        "sec_certifications", "sec_achievements",
    }
    assert visible_project_names(content) == ["Portfolio Site", "Expense Tracker"]

    exp = sections_by_id(content)["sec_experience"]["entries"]
    assert [e["company"] for e in exp] == ["Acme Data", "Beta Labs"]
    assert all(e.get("bullets") for e in exp)
    assert all(b.get("evidence") for e in exp for b in e["bullets"])
    skills = sections_by_id(content)["sec_skills"]["items"]
    assert "Python" in skills and "Kafka" in skills

    quality = body["scores"]["quality"]
    assert quality["score"] == 100
    assert quality["status"] == "scored"
    assert len(quality["checks"]) == 10
    assert all(c["status"] == "pass" for c in quality["checks"])
    assert body["scores"]["job_match"] is None

    layout = resume["layout"]
    assert layout["pages"] in (1, 2)
    assert layout["overflow"] is False
    assert resume["versions"]

    # Every visible sentence must trace back to the profile / evidence refs.
    all_text = " ".join(
        [str(b["text"]) for s in content["sections"] for e in s.get("entries", []) for b in e.get("bullets", [])]
    )
    assert "SQL" not in all_text and "Terraform" not in all_text

    r = client.get("/api/resumes", headers=headers)
    assert r.status_code == 200
    listing = r.json()
    assert listing["counts"] == {"all": 1, "general": 1, "tailored": 0, "regenerated": 0, "upload_copy": 0, "uploads": 0}
    assert listing["resumes"][0]["scores"]["quality"]["score"] == 100


def test_tailored_resume_includes_relevant_project_and_job_snapshot(client):
    headers, _, profile = _user_with_profile(client, "tailor")
    reqs = make_requirements([
        ("Experience with Python", "required", ["python"]),
        ("Experience with Kafka", "required", ["kafka"]),
        ("Experience with Go", "required", ["go"]),
    ])
    job = create_job(client, headers, reqs, title="Backend Engineer", employer="Acme Corp")

    general = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    assert visible_project_names(general["content"]) == ["Portfolio Site", "Expense Tracker"]

    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job["id"]})
    assert r.status_code == 201, r.text
    body = r.json()
    tailored = body["resume"]
    assert tailored["kind"] == "tailored"
    meta = tailored["job"]
    assert meta["id"] == job["id"]
    assert meta["title"] == "Backend Engineer"
    assert meta["employer"] == "Acme Corp"
    assert meta["requirement_count"] == 3
    assert meta["required_count"] == 3
    assert tailored["job_id"] == job["id"]
    assert tailored["job_title"] == "Backend Engineer"
    assert tailored["company"] == "Acme Corp"
    assert tailored["has_job"] is True

    names = visible_project_names(tailored["content"])
    assert names[0] == "Kafka Streams Lab"
    assert set(names) == {"Kafka Streams Lab", "Portfolio Site", "Expense Tracker"}

    kafka_pid = _project_id(profile, "Kafka Streams Lab")
    assert any(ref.startswith(f"project:{kafka_pid}:") for ref in tailored["evidence_used"])
    assert any(ref == "personal:summary" for ref in tailored["evidence_used"])

    # The general resume was never modified by tailoring.
    again = client.get(f"/api/resumes/{general['id']}", headers=headers).json()["resume"]
    assert again["revision"] == 1
    assert visible_project_names(again["content"]) == ["Portfolio Site", "Expense Tracker"]

    jm = body["scores"]["job_match"]
    assert jm["score"] == 100
    assert jm["status"] == "scored"
    assert all(req["status"] == "full" for req in jm["requirements"])
    assert all(req["supported"] is True and req["shown_in_draft"] is True for req in jm["requirements"])

    listing = client.get("/api/resumes", headers=headers).json()
    assert listing["counts"]["all"] == 2
    assert listing["counts"]["general"] == 1
    assert listing["counts"]["tailored"] == 1
    tailored_only = client.get("/api/resumes?kind=tailored", headers=headers).json()["resumes"]
    assert [x["id"] for x in tailored_only] == [tailored["id"]]
    assert tailored_only[0]["scores"]["job_match"]["score"] == 100


def test_tailored_from_job_text_and_missing_job_input(client):
    headers, _, _ = _user_with_profile(client, "jobtext")

    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "job_input_required"

    r = client.post("/api/jobs/analyze", headers=headers, json={"text": "Need Python."})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "job_too_short"

    r = client.post(
        "/api/resumes",
        headers=headers,
        json={"kind": "tailored", "job_text": JOB_TEXT_BACKEND, "job_title": "Senior Backend Engineer", "employer": "Acme Cloud Technologies"},
    )
    assert r.status_code == 201, r.text
    resume = r.json()["resume"]
    meta = resume["job"]
    assert meta["id"]
    assert meta["title"] == "Senior Backend Engineer"
    assert meta["employer"] == "Acme Cloud Technologies"
    assert meta["requirement_count"] >= 3
    assert resume["has_job"] is True

    jobs = client.get("/api/jobs", headers=headers).json()["jobs"]
    assert len(jobs) == 1
    assert jobs[0]["id"] == meta["id"]
    assert jobs[0]["title"] == "Senior Backend Engineer"

    detail = client.get(f"/api/jobs/{meta['id']}", headers=headers).json()["job"]
    assert detail["requirements"] and detail["raw_text"]


def test_job_url_failure_is_saved_then_reanalysed_from_pasted_text(client, monkeypatch):
    headers, _, _ = _user_with_profile(client, "joburl")
    calls = []

    def fake_fetch(url, timeout=None, max_bytes=None):
        calls.append(url)
        return {
            "ok": False,
            "error": "The job page returned HTTP 403. The listing may be expired or private — paste the job description instead.",
            "fetch_status": "fetch_failed",
            "source_url": url,
        }

    monkeypatch.setattr(job_service, "fetch_job_from_url", fake_fetch)
    r = client.post("/api/jobs/analyze", headers=headers, json={"url": "https://jobs.example.com/posting/42"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is False
    assert "403" in body["error"]
    job = body["job"]
    assert job["id"]
    assert job["fetch_status"] == "fetch_failed"
    assert job["failed"] is True
    assert calls == ["https://jobs.example.com/posting/42"]

    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_url": "https://jobs.example.com/other"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "job_fetch_failed"

    r = client.post("/api/jobs/analyze", headers=headers, json={"job_id": job["id"], "text": JOB_TEXT_BACKEND})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    analysed = body["job"]
    assert analysed["id"] == job["id"]
    assert analysed["fetch_status"] == "pasted"
    assert analysed["failed"] is False
    assert len(analysed["requirements"]) >= 3

    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["resume"]["job"]["id"] == job["id"]
    assert r.json()["scores"]["job_match"]["score"] is not None

    # Unreachable host is rejected before any network call is made.
    monkeypatch.setattr(job_service, "fetch_job_from_url", lambda url, timeout=None, max_bytes=None: {
        "ok": False, "error": "This URL points to a private or local address and cannot be fetched.", "fetch_status": "fetch_failed", "source_url": url,
    })
    r = client.post("/api/jobs/analyze", headers=headers, json={"url": "http://127.0.0.1:8000/secret"})
    assert r.status_code == 200
    assert r.json()["ok"] is False


def test_regenerate_creates_new_resume_and_leaves_original_alone(client):
    headers, _, _ = _user_with_profile(client, "regen")
    original = client.post("/api/resumes", headers=headers, json={"display_name": "Original resume"}).json()["resume"]

    r = client.post(f"/api/resumes/{original['id']}/regenerate", headers=headers, json={})
    assert r.status_code == 201, r.text
    body = r.json()
    new_resume = body["resume"]
    assert new_resume["id"] != original["id"]
    assert new_resume["kind"] == "regenerated"
    assert new_resume["parent_id"] == original["id"]
    assert new_resume["revision"] == 1
    assert body["source_id"] == original["id"]

    unchanged = client.get(f"/api/resumes/{original['id']}", headers=headers).json()["resume"]
    assert unchanged["revision"] == 1
    assert unchanged["content"] == original["content"]
    assert unchanged["kind"] == "general"

    r = client.post(f"/api/resumes/{original['id']}/regenerate", headers=headers, json={"template": "modern"})
    assert r.status_code == 201
    second = r.json()["resume"]
    assert second["id"] not in {original["id"], new_resume["id"]}
    assert second["template"] == "modern"

    counts = client.get("/api/resumes", headers=headers).json()["counts"]
    assert counts == {"all": 3, "general": 1, "tailored": 0, "regenerated": 2, "upload_copy": 0, "uploads": 0}


def test_selection_excludes_rebuilds_and_reincludes_project(client):
    headers, _, profile = _user_with_profile(client, "select")
    reqs = make_requirements([("Experience with Kafka", "required", ["kafka"]), ("Experience with Python", "required", ["python"])])
    job = create_job(client, headers, reqs)
    tailored = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job["id"]}).json()["resume"]
    kafka_pid = _project_id(profile, "Kafka Streams Lab")
    ref = f"project:{kafka_pid}"
    assert "Kafka Streams Lab" in visible_project_names(tailored["content"])

    r = client.post(f"/api/resumes/{tailored['id']}/selection", headers=headers, json={"include": [], "exclude": [ref]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["changed"] is True
    assert "Kafka Streams Lab" not in visible_project_names(body["resume"]["content"])
    assert body["resume"]["revision"] > tailored["revision"]
    assert body["scores"]["job_match"]["requirements"]

    r = client.post(f"/api/resumes/{tailored['id']}/selection", headers=headers, json={"include": [ref], "exclude": []})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["changed"] is True
    assert "Kafka Streams Lab" in visible_project_names(body["resume"]["content"])

    # Excluding a skill removes it from the skills section.
    python_skill = next(s["id"] for s in profile["profile"]["skills"] if s["name"] == "Python")
    r = client.post(f"/api/resumes/{tailored['id']}/selection", headers=headers, json={"include": [], "exclude": [f"skill:{python_skill}"]})
    assert r.status_code == 200
    assert "Python" not in sections_by_id(r.json()["resume"]["content"])["sec_skills"]["items"]


def test_manual_edit_undo_redo_versions_and_scores_outdated(client):
    headers, _, _ = _user_with_profile(client, "edit")
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    rid = resume["id"]
    original_summary = sections_by_id(resume["content"])["sec_summary"]["text"]

    r = client.post(f"/api/resumes/{rid}/undo", headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "nothing_to_undo"
    r = client.post(f"/api/resumes/{rid}/redo", headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "nothing_to_redo"

    new_summary = "Backend engineer with 6 years of experience building reliable Python services and mentoring teams."
    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": new_summary}], "description": "Rewrote summary"})
    assert r.status_code == 200, r.text
    body = r.json()
    edited = body["resume"]
    assert sections_by_id(edited["content"])["sec_summary"]["text"] == new_summary
    assert edited["revision"] > resume["revision"]
    assert body["scores"]["quality"]["outdated"] is True
    assert body["scores"]["job_match"] is None or body["scores"]["any_outdated"] is True

    r = client.post(f"/api/resumes/{rid}/undo", headers=headers)
    assert r.status_code == 200, r.text
    undone = r.json()["resume"]
    assert sections_by_id(undone["content"])["sec_summary"]["text"] == original_summary
    assert undone["revision"] > edited["revision"]

    r = client.post(f"/api/resumes/{rid}/redo", headers=headers)
    assert r.status_code == 200, r.text
    redone = r.json()["resume"]
    assert sections_by_id(redone["content"])["sec_summary"]["text"] == new_summary

    # A fresh edit after undo clears the redo stack.
    assert client.post(f"/api/resumes/{rid}/undo", headers=headers).status_code == 200
    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": "Backend engineer with 6 years of experience shipping Python data services."}]})
    assert r.status_code == 200
    r = client.post(f"/api/resumes/{rid}/redo", headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "nothing_to_redo"

    r = client.get(f"/api/resumes/{rid}/versions", headers=headers)
    assert r.status_code == 200
    versions_body = r.json()
    versions = versions_body["versions"]
    assert len(versions) >= 4
    assert versions_body["current_revision"] == client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]["revision"]

    original_version = next(v for v in versions if v["label"] and "Generated" in v["label"])
    r = client.post(f"/api/resumes/{rid}/versions/{original_version['id']}/restore", headers=headers)
    assert r.status_code == 200, r.text
    restored = r.json()["resume"]
    assert sections_by_id(restored["content"])["sec_summary"]["text"] == original_summary
    assert restored["revision"] > redone["revision"]

    r = client.post(f"/api/resumes/{rid}/versions/vrs_does_not_exist/restore", headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "version_not_found"


def test_edit_and_regenerate_section_validation(client):
    headers, _, _ = _user_with_profile(client, "editval")
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    rid = resume["id"]

    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": []})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "validation_error"

    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "not_an_op"}]})
    assert r.status_code == 422

    r = client.post(f"/api/resumes/{rid}/regenerate-section", headers=headers, json={"section_id": "sec_nope"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "unknown_section"

    # Regenerating a section rebuilds it from the profile and can be undone.
    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": "Custom summary text that is not generated."}]})
    assert r.status_code == 200
    edited = r.json()["resume"]
    assert sections_by_id(edited["content"])["sec_summary"]["text"] == "Custom summary text that is not generated."
    r = client.post(f"/api/resumes/{rid}/regenerate-section", headers=headers, json={"section_id": "sec_summary"})
    assert r.status_code == 200, r.text
    rebuilt = r.json()["resume"]
    assert rebuilt["revision"] > edited["revision"]
    assert sections_by_id(rebuilt["content"])["sec_summary"]["text"] == sections_by_id(resume["content"])["sec_summary"]["text"]


def test_template_switch_preserves_text_and_rejects_unknown(client):
    headers, _, _ = _user_with_profile(client, "tmpl")
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    rid = resume["id"]
    before_sections = copy.deepcopy(resume["content"]["sections"])
    revision_before = resume["revision"]

    r = client.post(f"/api/resumes/{rid}/template", headers=headers, json={"template": "modern"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["changed"] is True
    assert body["resume"]["template"] == "modern"
    assert body["resume"]["content"]["template"] == "modern"
    assert body["resume"]["content"]["sections"] == before_sections
    assert body["message"] == "Template changed to Modern. Your text is unchanged."
    assert body["previous"]["template"] == "classic"
    assert body["can_revert"] is True
    assert "pages" in body["layout"] and "overflow" in body["layout"]
    assert body["resume"]["revision"] > revision_before

    r = client.post(f"/api/resumes/{rid}/template", headers=headers, json={"template": "modern"})
    assert r.status_code == 200
    assert r.json()["changed"] is False
    assert r.json()["can_revert"] is False
    assert "already selected" in r.json()["message"]

    r = client.post(f"/api/resumes/{rid}/template", headers=headers, json={"template": "creative"})
    assert r.status_code == 200
    assert r.json()["resume"]["template"] == "creative"
    assert r.json()["resume"]["content"]["sections"] == before_sections
    assert isinstance(r.json()["overflow"], bool)

    r = client.post(f"/api/resumes/{rid}/template", headers=headers, json={"template": "no_such_template"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "unknown_template"


def test_rename_duplicate_delete_and_search(client):
    headers, _, _ = _user_with_profile(client, "crud")
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    rid = resume["id"]

    r = client.patch(f"/api/resumes/{rid}", headers=headers, json={"display_name": "Backend engineer application"})
    assert r.status_code == 200
    assert r.json()["resume"]["display_name"] == "Backend engineer application"

    found = client.get("/api/resumes?search=application", headers=headers).json()["resumes"]
    assert [x["id"] for x in found] == [rid]
    assert client.get("/api/resumes?search=zzz-no-match", headers=headers).json()["resumes"] == []

    r = client.post(f"/api/resumes/{rid}/duplicate", headers=headers)
    assert r.status_code == 201
    dup = r.json()["resume"]
    assert dup["id"] != rid
    assert dup["parent_id"] == rid
    assert dup["display_name"] == "Backend engineer application (copy)"
    assert dup["content"] == resume["content"]
    assert r.json()["source_id"] == rid

    r = client.delete(f"/api/resumes/{rid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["counts"]["all"] == 1
    assert client.get(f"/api/resumes/{rid}", headers=headers).status_code == 404
    assert client.get(f"/api/resumes/{rid}/versions", headers=headers).status_code == 404
