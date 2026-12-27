from __future__ import annotations

import copy

from helpers import (
    JOB_TEXT_BACKEND,
    chat,
    create_job,
    decide,
    docx_from_lines,
    docx_text,
    make_requirements,
    pdf_text,
    register,
    resume_new_lines,
    resume_old_lines,
    sections_by_id,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

REQS = [
    ("Experience with Python", "required", ["python"]),
    ("Experience with Kafka", "required", ["kafka"]),
    ("Experience with Go", "required", ["go"]),
    ("Experience with Terraform", "required", ["terraform"]),
    ("Experience with AWS", "preferred", ["aws"]),
    ("Experience with SQL", "preferred", ["sql"]),
]


def test_full_career_flow_two_uploads_general_tailored_regenerated_and_export(client):
    headers, user = register(client, "e2e", name="Jane New")
    profile_before = client.get("/api/profile", headers=headers).json()
    assert profile_before["has_usable_content"] is False

    # --- 1. Upload two originals ------------------------------------------------
    files = [
        ("files", ("resume.docx", docx_from_lines(resume_old_lines()), DOCX_MIME)),
        ("files", ("resume.docx", docx_from_lines(resume_new_lines()), DOCX_MIME)),
    ]
    r = client.post("/api/uploads", headers=headers, files=files)
    assert r.status_code == 200, r.text
    body = r.json()
    ups = body["uploads"]
    assert len(ups) == 2
    assert all(u["status"] == "complete" for u in ups)
    assert sorted(u["upload_order"] for u in ups) == [1, 2]
    assert body["profile_revision"] == 2
    assert body["import_status"]["has_usable_content"] is True

    profile = client.get("/api/profile", headers=headers).json()["profile"]
    assert profile["personal"]["name"] == "Jane New"
    assert profile["personal"]["email"] == "jane.new@example.com"
    companies = {e["company"] for e in profile["experience"]}
    assert {"New Co", "Old Co"} <= companies
    skills = {s["name"] for s in profile["skills"]}
    assert {"Python", "Kafka", "Go", "SQLite", "Excel"} <= skills
    assert {e["institution"] for e in profile["education"]} == {"New University", "Old University"}

    # --- 2. Analyse a job posting (paste) and refine its requirements -----------
    r = client.post("/api/jobs/analyze", headers=headers, json={"text": JOB_TEXT_BACKEND, "title": "Backend Engineer", "employer": "Acme Corp"})
    assert r.status_code == 200, r.text
    analysed = r.json()
    assert analysed["ok"] is True
    job_id = analysed["job"]["id"]
    assert len(analysed["job"]["requirements"]) >= 3
    r = client.put(f"/api/jobs/{job_id}/requirements", headers=headers, json={"requirements": make_requirements(REQS)})
    assert r.status_code == 200
    job = r.json()["job"]
    assert len(job["requirements"]) == 6

    # --- 3. General resume ------------------------------------------------------
    r = client.post("/api/resumes", headers=headers, json={"display_name": "General resume", "template": "classic"})
    assert r.status_code == 201, r.text
    general = r.json()["resume"]
    assert general["kind"] == "general" and general["template"] == "classic"
    assert general["parent_id"] is None
    assert general["job_id"] is None
    assert r.json()["scores"]["job_match"] is None
    assert 0 <= r.json()["scores"]["quality"]["score"] <= 100
    assert r.json()["scores"]["quality"]["status"] == "scored"
    exp = sections_by_id(general["content"])["sec_experience"]["entries"]
    assert {e["company"] for e in exp} == {"New Co", "Old Co"}
    assert "New Co" in general["text_preview"] and "Old Co" in general["text_preview"]

    # --- 4. Tailored resume from the analysed job -------------------------------
    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job_id})
    assert r.status_code == 201, r.text
    tailored_body = r.json()
    tailored = tailored_body["resume"]
    rid = tailored["id"]
    assert tailored["kind"] == "tailored"
    assert tailored["job"]["id"] == job_id
    assert tailored["job"]["title"] == "Backend Engineer"
    assert tailored["job"]["employer"] == "Acme Corp"
    assert tailored["job"]["requirement_count"] == 6
    assert tailored["parent_id"] is None
    assert "Backend Engineer" in tailored["display_name"]
    jm = tailored_body["scores"]["job_match"]
    initial_score = jm["score"]
    assert isinstance(initial_score, int)
    assert jm["outdated"] is False
    req_by_display = {x["display"]: x for x in jm["requirements"]}
    assert req_by_display["Experience with Terraform"]["status"] == "none"
    assert req_by_display["Experience with Python"]["status"] == "full"
    assert req_by_display["Experience with Kafka"]["status"] == "full"
    assert req_by_display["Experience with Go"]["status"] == "full"
    assert "Terraform" not in tailored["text_preview"]
    assert "AWS" not in tailored["text_preview"]

    # --- 5. Regenerate the tailored resume (a new resume; original untouched) ---
    r = client.post(f"/api/resumes/{rid}/regenerate", headers=headers, json={})
    assert r.status_code == 201, r.text
    regen = r.json()["resume"]
    assert regen["id"] not in {rid, general["id"]}
    assert regen["kind"] == "regenerated"
    assert regen["parent_id"] == rid
    assert regen["job"]["id"] == job_id
    assert regen["job"]["requirement_count"] == 6
    assert r.json()["scores"]["job_match"]["score"] == initial_score
    source = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    assert source["revision"] == 1
    assert source["content"] == tailored["content"]

    # Two uploaded originals + three generated resumes = five items in the library.
    listing = client.get("/api/resumes", headers=headers).json()
    assert listing["counts"] == {"all": 3, "general": 1, "tailored": 1, "regenerated": 1, "upload_copy": 0, "uploads": 2}
    assert len(client.get("/api/uploads", headers=headers).json()["uploads"]) == 2
    assert {x["kind"] for x in listing["resumes"]} == {"general", "tailored", "regenerated"}
    assert all(x["scores"]["quality"]["score"] is not None for x in listing["resumes"])

    # --- 6. Answer a gap as a draft-only fact; score rises; no profile change ---
    profile_rev_before = client.get("/api/profile", headers=headers).json()["revision"]
    tf = req_by_display["Experience with Terraform"]
    answer_text = "I have used Terraform to manage staging infrastructure for two years at New Co."
    r = client.put(f"/api/resumes/{rid}/answers", headers=headers, json={"requirement_id": tf["id"], "answer": answer_text, "save_to_profile": False})
    assert r.status_code == 200, r.text
    assert r.json()["scores"]["job_match"]["outdated"] is True
    assert r.json()["scores"]["job_match"]["score"] == initial_score
    assert client.get("/api/profile", headers=headers).json()["revision"] == profile_rev_before

    sc = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers).json()
    jm = sc["job_match"]
    assert jm["score"] == initial_score + 20
    assert jm["outdated"] is False
    tf_now = next(x for x in jm["requirements"] if x["display"] == "Experience with Terraform")
    assert tf_now["status"] == "full"
    assert tf_now["supported"] is True and tf_now["shown_in_draft"] is False
    assert tf_now["evidence"][0]["ref"].startswith("answer:ans_")
    # SQL is partly supported through SQLite, so 5 requirements are supported, 3 shown.
    assert jm["shown_summary"]["supported"] == 5
    assert jm["shown_summary"]["shown"] == 3
    assert jm["shown_summary"]["label"] == "3 of 5 supported requirements shown in this resume"
    draft_sug = next(s for s in sc["suggestions"] if s["id"] == f"draft_{tf['id']}")
    r = client.post(f"/api/resumes/{rid}/suggestions/{draft_sug['id']}/apply", headers=headers)
    assert r.status_code == 200, r.text
    assert "Terraform" in sections_by_id(r.json()["resume"]["content"])["sec_skills"]["items"]
    sc = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers).json()
    assert sc["job_match"]["score"] == initial_score + 20
    assert sc["job_match"]["shown_summary"]["shown"] == 4
    assert sc["job_match"]["shown_summary"]["supported"] == 5
    assert sc["job_match"]["shown_summary"]["label"] == "4 of 5 supported requirements shown in this resume"
    assert client.get("/api/profile", headers=headers).json()["revision"] == profile_rev_before

    # --- 7. Chat template switch with approval ---------------------------------
    before_rev = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    body = chat(client, headers, rid, "use the modern template")
    assert body["reply"]["intent"] == "template"
    tpl_prop = body["proposals"][0]
    assert tpl_prop["kind"] == "template" and tpl_prop["template"] == "modern"
    assert client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]["template"] == "classic"
    d = decide(client, headers, rid, accept=True)
    assert d["applied"] is True and d["accepted"] == [tpl_prop["edit_id"]]
    assert d["resume"]["template"] == "modern"
    assert d["resume"]["content"]["sections"] == before_rev["content"]["sections"]
    assert d["resume"]["revision"] > before_rev["revision"]

    # --- 8. Manual edit, undo, redo ---------------------------------------------
    current = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    custom_summary = "Backend engineer with 6 years of experience building reliable Python and Kafka services for data platforms."
    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": custom_summary}]})
    assert r.status_code == 200
    edited = r.json()["resume"]
    assert sections_by_id(edited["content"])["sec_summary"]["text"] == custom_summary
    assert r.json()["scores"]["quality"]["outdated"] is True
    r = client.post(f"/api/resumes/{rid}/undo", headers=headers)
    assert r.status_code == 200
    assert sections_by_id(r.json()["resume"]["content"])["sec_summary"]["text"] == sections_by_id(current["content"])["sec_summary"]["text"]
    r = client.post(f"/api/resumes/{rid}/redo", headers=headers)
    assert r.status_code == 200
    assert sections_by_id(r.json()["resume"]["content"])["sec_summary"]["text"] == custom_summary
    sc = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers).json()
    assert sc["quality"]["outdated"] is False
    assert sc["job_match"]["score"] == initial_score + 20

    # --- 9. Export PDF and DOCX; download and verify text -----------------------
    exports = []
    for fmt in ("pdf", "docx"):
        r = client.post(f"/api/resumes/{rid}/export", headers=headers, json={"format": fmt})
        assert r.status_code == 200, r.text
        rec = r.json()["export"]
        assert rec["status"] == "ready" and rec["format"] == fmt
        assert rec["ats_check"]["checks"]
        assert isinstance(rec["ats_check"]["ats_friendly"], bool)
        exports.append(rec)

    pdf_resp = client.get(exports[0]["download_url"], headers=headers)
    assert pdf_resp.status_code == 200 and pdf_resp.content.startswith(b"%PDF")
    ptext = pdf_text(pdf_resp.content)
    for needle in ("Jane New", "jane.new@example.com", "New Co", "Old Co", "Python", "Kafka", "Terraform", custom_summary[:40]):
        assert needle in ptext, needle
    for forbidden in ("Job Match", "Resume Quality", "100 / 100", "suggestion", "Evidence"):
        assert forbidden.lower() not in ptext.lower() or forbidden == "100 / 100" and "100 / 100" not in ptext

    docx_resp = client.get(exports[1]["download_url"], headers=headers)
    assert docx_resp.status_code == 200 and docx_resp.content[:2] == b"PK"
    dtext = docx_text(docx_resp.content)
    for needle in ("Jane New", "New Co", "Old Co", "Terraform", custom_summary[:40]):
        assert needle in dtext, needle
    assert "job match" not in dtext.lower()
    assert "resume quality" not in dtext.lower()
    assert "100 / 100" not in dtext

    history = client.get(f"/api/resumes/{rid}/exports", headers=headers).json()["exports"]
    assert {e["id"] for e in history} == {e["id"] for e in exports}

    # --- 10. Another account cannot see or download any of it -------------------
    headers_b, _ = register(client, "e2e-other")
    for path in (
        f"/api/resumes/{rid}",
        f"/api/resumes/{rid}/scores",
        f"/api/resumes/{rid}/versions",
        f"/api/resumes/{rid}/exports",
        f"/api/resumes/{general['id']}",
        f"/api/uploads/{ups[0]['id']}",
        f"/api/jobs/{job_id}",
        exports[0]["download_url"],
    ):
        r = client.get(path, headers=headers_b)
        assert r.status_code == 404, (path, r.status_code, r.text)
    other_listing = client.get("/api/resumes", headers=headers_b).json()
    assert other_listing["resumes"] == [] and other_listing["counts"]["uploads"] == 0
    assert client.get("/api/jobs", headers=headers_b).json()["jobs"] == []

    # --- 11. Deleting the general resume updates counts; uploads stay -----------
    r = client.delete(f"/api/resumes/{general['id']}", headers=headers)
    assert r.status_code == 200
    counts = r.json()["counts"]
    assert counts == {"all": 2, "general": 0, "tailored": 1, "regenerated": 1, "upload_copy": 0, "uploads": 2}
    assert client.get(f"/api/resumes/{rid}", headers=headers).status_code == 200
