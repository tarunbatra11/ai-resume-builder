from __future__ import annotations

from helpers import (
    chat,
    create_job,
    decide,
    make_requirements,
    register,
    rich_profile,
    sections_by_id,
    visible_project_names,
)

SIX_REQS = [
    ("Experience with Python", "required", ["python"]),
    ("Experience with Kafka", "required", ["kafka"]),
    ("Experience with Go", "required", ["go"]),
    ("Experience with Terraform", "required", ["terraform"]),
    ("Experience with AWS", "preferred", ["aws"]),
    ("Experience with SQL", "preferred", ["sql"]),
]


def _setup(client, prefix="score"):
    headers, user = register(client, prefix)
    saved = client.put("/api/profile", headers=headers, json={"data": rich_profile()}).json()
    return headers, user, saved["profile"]


def _tailored_for(client, headers, specs):
    job = create_job(client, headers, make_requirements(specs))
    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job["id"]})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["resume"], body["scores"], job


def test_quality_score_85_eight_pass_one_partial_one_fail(client):
    headers, _ = register(client, "q85")
    lean = rich_profile(include_education=False, skills=["Python", "Kafka"])
    client.put("/api/profile", headers=headers, json={"data": lean})
    body = client.post("/api/resumes", headers=headers, json={}).json()
    resume = body["resume"]
    quality = body["scores"]["quality"]

    assert quality["status"] == "scored"
    assert quality["score"] == 85
    assert quality["earned"] == 85
    assert quality["possible"] == 100
    assert quality["applicable_count"] == 10
    assert quality["not_applicable"] == 0
    assert (quality["passed"], quality["partial"], quality["failed"]) == (8, 1, 1)
    assert quality["label"] == "85 / 100"
    assert quality["outdated"] is False
    assert len(quality["checks"]) == 10

    by_id = {c["id"]: c for c in quality["checks"]}
    assert by_id["skills"]["status"] == "partial"
    assert by_id["skills"]["points"] == 5
    assert by_id["education"]["status"] == "fail"
    assert by_id["education"]["points"] == 0
    for cid in ("contact", "summary", "experience_dates", "experience_bullets", "action_verbs", "quantified_impact", "length", "ats"):
        assert by_id[cid]["status"] == "pass", cid
    assert by_id["education"]["feedback"]
    assert by_id["skills"]["feedback"]

    r = client.get(f"/api/resumes/{resume['id']}/scores/quality", headers=headers)
    assert r.status_code == 200
    assert r.json()["quality"]["score"] == 85
    sug_ids = {s["id"] for s in r.json()["suggestions"]}
    assert {"q_skills", "q_education"} <= sug_ids

    # A fresh general resume built from a complete profile scores 100/100.
    headers2, _ = register(client, "q100")
    client.put("/api/profile", headers=headers2, json={"data": rich_profile()})
    full = client.post("/api/resumes", headers=headers2, json={}).json()
    assert full["scores"]["quality"]["score"] == 100
    assert full["scores"]["quality"]["passed"] == 10
    assert full["scores"]["quality"]["checks"] and all(c["status"] == "pass" for c in full["scores"]["quality"]["checks"])


def test_job_match_89_with_weighted_requirements(client):
    headers, _, _ = _setup(client, "jm89")
    specs = [
        ("Experience with Python", "required", ["python"]),
        ("Experience with Kafka", "required", ["kafka"]),
        ("Experience with Go", "required", ["go"]),
        ("Experience with Git", "required", ["git"]),
        ("Experience with Terraform", "preferred", ["terraform"]),
    ]
    resume, scores, job = _tailored_for(client, headers, specs)
    jm = scores["job_match"]
    assert jm["status"] == "scored"
    assert (jm["earned"], jm["total_weight"]) == (8.0, 9)
    assert jm["score"] == 89
    assert jm["summary_text"] == "89%"
    assert jm["label"] == "89 / 100" if jm.get("label") else True
    assert jm["unmet_mandatory"] == []
    assert jm["outdated"] is False
    assert jm["job_title"] == "Backend Engineer"
    assert jm["employer"] == "Acme Corp"

    statuses = {r["display"]: r for r in jm["requirements"]}
    for label in ("Experience with Python", "Experience with Kafka", "Experience with Go", "Experience with Git"):
        req = statuses[label]
        assert req["status"] == "full"
        assert req["supported"] is True and req["shown_in_draft"] is True
        assert req["earned"] == req["weight"]
    gap = statuses["Experience with Terraform"]
    assert gap["status"] == "none"
    assert gap["supported"] is False and gap["shown_in_draft"] is False
    assert gap["earned"] == 0 and gap["weight"] == 1
    assert gap["priority"] == "preferred"
    assert gap["evidence"] == []
    assert gap["draft_assessment"] == "not_supported"
    assert gap["gap_question"] and "Terraform" in gap["gap_question"]

    assert jm["shown_summary"] == {
        "supported": 4,
        "shown": 4,
        "total": 5,
        "label": "4 of 4 supported requirements shown in this resume",
        "summary": "4 of 4 supported requirements shown in this resume.",
    }

    r = client.get(f"/api/resumes/{resume['id']}/scores/job-match", headers=headers)
    assert r.status_code == 200
    assert r.json()["job_match"]["score"] == 89
    gap_sugs = [s for s in r.json()["suggestions"] if s["id"] == f"gap_{gap['id']}"]
    assert len(gap_sugs) == 1
    assert gap_sugs[0]["kind"] == "question"
    assert gap_sugs[0]["action"] is None
    assert gap_sugs[0]["severity"] == "low"


def test_gap_question_draft_only_answer_and_apply_suggestion(client):
    headers, _, profile = _setup(client, "jm6080")
    resume, scores, job = _tailored_for(client, headers, SIX_REQS)
    rid = resume["id"]
    jm = scores["job_match"]
    assert (jm["score"], jm["earned"], jm["total_weight"]) == (60, 6.0, 10)
    assert jm["shown_summary"]["supported"] == 3 and jm["shown_summary"]["shown"] == 3
    assert jm["shown_summary"]["total"] == 6
    reqs = {r["display"]: r for r in jm["requirements"]}
    tf = reqs["Experience with Terraform"]
    aws = reqs["Experience with AWS"]
    sql = reqs["Experience with SQL"]
    assert tf["status"] == "none" and tf["priority"] == "required"
    assert aws["priority"] == "preferred" and sql["priority"] == "preferred"

    # Gaps stay visible and are never auto-filled with invented facts.
    text = resume["text_preview"]
    assert "Terraform" not in text and "AWS" not in text and "SQL" not in text
    all_sugs = client.get(f"/api/resumes/{rid}/suggestions", headers=headers).json()["suggestions"]
    sug_by_id = {s["id"]: s for s in all_sugs}
    assert f"gap_{tf['id']}" in sug_by_id and f"gap_{aws['id']}" in sug_by_id and f"gap_{sql['id']}" in sug_by_id
    assert sug_by_id[f"gap_{tf['id']}"]["severity"] == "high"
    assert sug_by_id[f"gap_{aws['id']}"]["severity"] == "low"

    # Questions must be answered, not auto-applied.
    r = client.post(f"/api/resumes/{rid}/suggestions/gap_{tf['id']}/apply", headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "needs_answer"
    r = client.post(f"/api/resumes/{rid}/suggestions/gap_nope/dismiss", headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "suggestion_not_found"

    # Answer the required Terraform gap as a draft-only fact.
    answer_text = "I have used Terraform to manage staging infrastructure for two years at Acme Data."
    r = client.put(f"/api/resumes/{rid}/answers", headers=headers, json={"requirement_id": tf["id"], "answer": answer_text, "save_to_profile": False})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"]["fact"]["requirement_id"] == tf["id"]
    assert body["answer"]["fact"]["answer"] == answer_text
    assert body["answer"]["saved_to_profile"] is None
    assert body["resume"]["draft_only_facts"][0]["answer"] == answer_text
    assert body["resume"]["revision"] == resume["revision"]
    assert body["scores"]["job_match"]["score"] == 60
    assert body["scores"]["job_match"]["outdated"] is True
    prof_after = client.get("/api/profile", headers=headers).json()
    assert prof_after["revision"] == 1
    assert len(prof_after["profile"]["achievements"]) == len(profile["achievements"])

    # Reassess: the answered required gap now counts, score rises 60 -> 80.
    r = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers)
    assert r.status_code == 200, r.text
    sc = r.json()
    jm = sc["job_match"]
    assert jm["score"] == 80
    assert (jm["earned"], jm["total_weight"]) == (8.0, 10)
    assert jm["outdated"] is False
    assert sc["any_outdated"] is False
    reqs = {r["display"]: r for r in jm["requirements"]}
    tf2 = reqs["Experience with Terraform"]
    assert tf2["status"] == "full"
    assert tf2["supported"] is True
    assert tf2["shown_in_draft"] is False
    assert tf2["evidence"] and tf2["evidence"][0]["ref"].startswith("answer:ans_")
    assert reqs["Experience with AWS"]["status"] == "none"
    assert reqs["Experience with SQL"]["status"] == "none"
    assert jm["shown_summary"]["supported"] == 4
    assert jm["shown_summary"]["shown"] == 3
    assert jm["shown_summary"]["label"] == "3 of 4 supported requirements shown in this resume"

    # A draft suggestion now offers to show the answered skill in this resume only.
    draft_id = f"draft_{tf['id']}"
    sugs = {s["id"]: s for s in sc["suggestions"]}
    assert draft_id in sugs
    assert sugs[draft_id]["kind"] == "draft"
    assert sugs[draft_id]["action"]["action"] == "add_skill"
    assert sugs[draft_id]["action"]["skill"] == "Terraform"
    assert f"gap_{tf['id']}" not in sugs
    assert f"gap_{aws['id']}" in sugs

    r = client.post(f"/api/resumes/{rid}/suggestions/{draft_id}/apply", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applied"] is True
    skills = sections_by_id(body["resume"]["content"])["sec_skills"]["items"]
    assert "Terraform" in skills
    assert body["resume"]["revision"] > resume["revision"]
    assert not any(s["id"] == draft_id for s in body["suggestions"])
    assert f"gap_{aws['id']}" in {s["id"] for s in body["suggestions"]}

    # Reassess after the edit: 80%, 4 of 4 supported requirements shown.
    r = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers)
    jm = r.json()["job_match"]
    assert jm["score"] == 80
    assert jm["shown_summary"]["shown"] == 4
    assert jm["shown_summary"]["label"] == "4 of 4 supported requirements shown in this resume"
    reqs = {r["display"]: r for r in jm["requirements"]}
    assert reqs["Experience with Terraform"]["shown_in_draft"] is True
    assert not any(s["id"] == draft_id for s in r.json()["suggestions"])

    # The draft-only answer never leaked into the profile.
    prof_final = client.get("/api/profile", headers=headers).json()
    assert prof_final["revision"] == 1
    assert all("Terraform" not in s["name"] for s in prof_final["profile"]["skills"])
    assert all("Terraform" not in a.get("description", "") for a in prof_final["profile"]["achievements"])

    # Unanswered gaps stay unanswered and visible: no skip endpoint, no invention.
    remaining = {s["id"] for s in r.json()["suggestions"]}
    assert {f"gap_{aws['id']}", f"gap_{sql['id']}"} <= remaining


def test_answer_validation_errors(client):
    headers, _, _ = _setup(client, "ansval")
    resume, _, _ = _tailored_for(client, headers, SIX_REQS)
    rid = resume["id"]
    jm = client.get(f"/api/resumes/{rid}/scores/job-match", headers=headers).json()["job_match"]
    tf = next(r for r in jm["requirements"] if "Terraform" in r["text"])

    r = client.put(f"/api/resumes/{rid}/answers", headers=headers, json={"requirement_id": "req_missing", "answer": "I used Terraform."})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "requirement_not_found"

    r = client.put(f"/api/resumes/{rid}/answers", headers=headers, json={"requirement_id": tf["id"], "answer": "   "})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "empty_answer"

    r = client.put(f"/api/resumes/{rid}/answers", headers=headers, json={"requirement_id": tf["id"], "answer": ""})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "validation_error"

    r = client.get("/api/resumes/res_missing/scores", headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "resume_not_found"


def test_answer_saved_to_profile_adds_achievement_and_raises_score(client):
    headers, _, profile = _setup(client, "anssave")
    resume, scores, _ = _tailored_for(client, headers, SIX_REQS)
    rid = resume["id"]
    sql = next(r for r in scores["job_match"]["requirements"] if "SQL" in r["text"])
    achievements_before = len(profile["achievements"])

    r = client.put(
        f"/api/resumes/{rid}/answers",
        headers=headers,
        json={
            "requirement_id": sql["id"],
            "answer": "I have used SQL to write reporting queries for sales dashboards at Beta Labs.",
            "save_to_profile": True,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    saved = body["answer"]["saved_to_profile"]
    assert saved and saved["achievement_id"].startswith("ach_")
    assert saved["name"] == "Experience with SQL"
    assert saved["description"].startswith("I have used SQL")
    assert body["resume"]["revision"] == resume["revision"]
    assert body["scores"]["job_match"]["outdated"] is True

    prof = client.get("/api/profile", headers=headers).json()
    assert prof["revision"] == 2
    assert len(prof["profile"]["achievements"]) == achievements_before + 1
    assert prof["profile"]["achievements"][-1]["description"].startswith("I have used SQL")
    assert all("SQL" != s["name"] for s in prof["profile"]["skills"])

    sc = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers).json()
    jm = sc["job_match"]
    assert jm["score"] == 70
    assert (jm["earned"], jm["total_weight"]) == (7.0, 10)
    sql_req = next(r for r in jm["requirements"] if "SQL" in r["text"])
    assert sql_req["status"] == "full"
    assert sql_req["supported"] is True
    assert any(ev["ref"].startswith("achievement:") for ev in sql_req["evidence"])


def test_shown_count_changes_with_selection_and_suggestion_reincludes_project(client):
    headers, _ = register(client, "shown")
    prof = rich_profile(
        skills=["Python", "Go", "TypeScript", "JavaScript", "Git", "Linux"],
        summary="Backend engineer with 5 years of experience building reliable data platforms in Python and Go. Reduced pipeline latency by 35% and mentored junior engineers on testing practices.",
    )
    prof["experience"][0]["responsibilities"][0] = "Built Python ingestion services processing 2 million events per day"
    prof["experience"][0]["tools"] = ["Python", "Go"]
    saved = client.put("/api/profile", headers=headers, json={"data": prof}).json()["profile"]
    kafka_pid = next(p["id"] for p in saved["projects"] if p["name"] == "Kafka Streams Lab")

    reqs = make_requirements([("Experience with Kafka", "required", ["kafka"]), ("Experience with Python", "required", ["python"])])
    job = create_job(client, headers, reqs)
    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job["id"]})
    assert r.status_code == 201
    resume = r.json()["resume"]
    rid = resume["id"]
    jm = r.json()["scores"]["job_match"]
    assert jm["score"] == 100
    assert jm["shown_summary"]["supported"] == 2 and jm["shown_summary"]["shown"] == 2
    kafka_req = next(x for x in jm["requirements"] if "Kafka" in x["text"])
    assert kafka_req["shown_in_draft"] is True
    assert "Kafka Streams Lab" in visible_project_names(resume["content"])

    # Excluding the project does not change profile support or the score, only what the draft shows.
    r = client.post(f"/api/resumes/{rid}/selection", headers=headers, json={"include": [], "exclude": [f"project:{kafka_pid}"]})
    assert r.status_code == 200
    body = r.json()
    assert "Kafka Streams Lab" not in visible_project_names(body["resume"]["content"])
    jm = body["scores"]["job_match"]
    assert jm["score"] == 100
    assert jm["shown_summary"]["supported"] == 2
    assert jm["shown_summary"]["shown"] == 1
    assert jm["shown_summary"]["label"] == "1 of 2 supported requirements shown in this resume"
    kafka_req = next(x for x in jm["requirements"] if "Kafka" in x["text"])
    assert kafka_req["status"] == "full"
    assert kafka_req["supported"] is True
    assert kafka_req["shown_in_draft"] is False
    assert kafka_req["draft_assessment"] == "missing"
    assert kafka_req["suggestion_action"]["action"] == "add_project"
    assert kafka_req["suggestion_action"]["project_id"] == kafka_pid

    # The suggestion reflects it in the draft and the shown counter goes back to 2/2.
    sc = client.get(f"/api/resumes/{rid}/scores", headers=headers).json()
    draft_sug = next(s for s in sc["suggestions"] if s["id"] == f"draft_{kafka_req['id']}")
    assert draft_sug["action"]["action"] == "add_project"
    r = client.post(f"/api/resumes/{rid}/suggestions/{draft_sug['id']}/apply", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applied"] is True
    assert "Kafka Streams Lab" in visible_project_names(body["resume"]["content"])
    assert body["scores"]["job_match"]["shown_summary"]["shown"] == 2
    sc = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers).json()
    assert sc["job_match"]["score"] == 100
    assert sc["job_match"]["shown_summary"]["label"] == "2 of 2 supported requirements shown in this resume"
    assert not any(s["id"] == f"draft_{kafka_req['id']}" for s in sc["suggestions"])


def test_unmet_mandatory_credential_and_unavailable_job_match(client):
    headers, _, _ = _setup(client, "lic")
    licence = [{
        "id": "req_license",
        "text": "Valid driver's license",
        "display": "Valid driver's license",
        "priority": "required",
        "category": "credential",
        "credential": "driver's license",
        "mandatory_minimum": True,
        "any_of": [],
        "all_of": [],
    }]
    job = create_job(client, headers, licence)
    r = client.post("/api/resumes", headers=headers, json={"kind": "tailored", "job_id": job["id"]})
    assert r.status_code == 201, r.text
    resume = r.json()["resume"]
    rid = resume["id"]
    jm = r.json()["scores"]["job_match"]
    assert jm["status"] == "scored"
    assert jm["score"] == 0
    assert jm["summary_text"] == "0%"
    assert (jm["earned"], jm["total_weight"]) == (0.0, 2)
    assert len(jm["unmet_mandatory"]) == 1
    unmet = jm["unmet_mandatory"][0]
    assert unmet["id"] == "req_license"
    assert unmet["display"] == "Valid driver's license"
    assert unmet["category"] == "credential"
    assert unmet["priority"] == "required"
    assert "license" in unmet["note"].lower()
    req = jm["requirements"][0]
    assert req["status"] == "none"
    assert req["unmet_minimum"] is True
    assert req["supported"] is False
    assert req["mandatory_minimum"] is True

    # With no usable requirements at all, Job Match is unavailable (no percentage).
    r = client.put(f"/api/jobs/{job['id']}/requirements", headers=headers, json={"requirements": []})
    assert r.status_code == 200
    cached = client.get(f"/api/resumes/{rid}/scores/job-match", headers=headers).json()
    assert cached["job_match"]["outdated"] is True
    assert cached["job_match"]["score"] == 0

    sc = client.get(f"/api/resumes/{rid}/scores?reassess=true", headers=headers).json()
    jm2 = sc["job_match"]
    assert jm2["status"] == "unavailable"
    assert jm2["score"] is None
    assert jm2["summary_text"] == "Job Match unavailable"
    assert jm2["unmet_mandatory"] == []
    assert jm2["requirements"] == []
    assert jm2["outdated"] is False
    assert "No clear requirements" in (jm2.get("note") or "")
    assert sc["suggestions"] == []


def test_scores_outdated_after_edits_then_reassess(client):
    headers, _, _ = _setup(client, "outdated")
    resume, scores, _ = _tailored_for(client, headers, SIX_REQS)
    rid = resume["id"]
    assert scores["quality"]["outdated"] is False
    assert scores["job_match"]["outdated"] is False

    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": "Backend engineer with 6 years of experience building reliable Python and Kafka data platforms."}]})
    assert r.status_code == 200
    sc = r.json()["scores"]
    assert sc["quality"]["outdated"] is True
    assert sc["quality"]["outdated_reason"]
    assert sc["any_outdated"] is True
    assert sc["quality"]["score"] == scores["quality"]["score"]

    r = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers)
    assert r.status_code == 200
    sc = r.json()
    assert sc["quality"]["outdated"] is False
    assert sc["job_match"]["outdated"] is False
    assert sc["any_outdated"] is False
    assert sc["job_match"]["score"] == 60

    # A profile change also makes Job Match outdated until reviewed again.
    prof = client.get("/api/profile", headers=headers).json()["profile"]
    prof["skills"].append({"id": "skl_sql_test", "name": "SQL", "proficiency": "", "years_experience": None})
    r = client.put("/api/profile", headers=headers, json={"data": prof})
    assert r.status_code == 200
    sc = client.get(f"/api/resumes/{rid}/scores", headers=headers).json()
    assert sc["job_match"]["outdated"] is True
    assert sc["job_match"]["score"] == 60
    sc = client.post(f"/api/resumes/{rid}/scores/reassess", headers=headers).json()
    assert sc["job_match"]["score"] == 70
    assert sc["job_match"]["outdated"] is False


def test_quality_suggestion_dismiss_and_non_applicable_apply(client):
    headers, _ = register(client, "sugq")
    lean = rich_profile(include_education=False, skills=["Python", "Kafka"])
    client.put("/api/profile", headers=headers, json={"data": lean})
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    rid = resume["id"]

    r = client.post(f"/api/resumes/{rid}/suggestions/q_skills/apply", headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "suggestion_not_applicable"

    r = client.post(f"/api/resumes/{rid}/suggestions/q_education/dismiss", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "q_education" in body["dismissed"]
    assert not any(s["id"] == "q_education" for s in body["suggestions"])

    r = client.get(f"/api/resumes/{rid}/suggestions", headers=headers)
    assert "q_education" in r.json()["dismissed"]
    assert not any(s["id"] == "q_education" for s in r.json()["suggestions"])

    r = client.post(f"/api/resumes/{rid}/suggestions/does_not_exist/apply", headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "suggestion_not_found"
