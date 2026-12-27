from __future__ import annotations

import copy

from helpers import (
    chat,
    decide,
    register,
    rich_profile,
    sections_by_id,
    visible_project_names,
)


def _setup(client, prefix="chat", **profile_kwargs):
    headers, user = register(client, prefix)
    data = rich_profile(**profile_kwargs)
    saved = client.put("/api/profile", headers=headers, json={"data": data}).json()
    resume = client.post("/api/resumes", headers=headers, json={}).json()["resume"]
    return headers, user, saved, resume


def _project_id(profile: dict, name: str) -> str:
    return next(p["id"] for p in profile["projects"] if p["name"] == name)


def test_chat_help_history_out_of_scope_and_validation(client):
    headers, _, _, resume = _setup(client, "chathelp", include_certification=False)
    rid = resume["id"]

    r = client.get(f"/api/resumes/{rid}/chat", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["chat"] == []
    assert body["pending_count"] == 0
    assert body["awaiting_project_choice"] is False

    body = chat(client, headers, rid, "help")
    assert body["reply"]["intent"] == "help"
    assert body["reply"]["role"] == "assistant"
    assert body["proposals"] == []
    assert body["pending_count"] == 0
    assert len(body["messages"]) == 2
    assert body["messages"][0]["role"] == "user" and body["messages"][0]["text"] == "help"
    assert body["messages"][1]["role"] == "assistant"
    assert "never invent" in body["reply"]["text"]

    body = chat(client, headers, rid, "write me a cover letter for google")
    assert body["reply"]["intent"] == "out_of_scope"
    assert body["proposals"] == []
    assert "outside what I can do" in body["reply"]["text"]
    assert "cover letter" in body["reply"]["text"].lower()

    body = chat(client, headers, rid, "asdf qwer zxcv")
    assert body["reply"]["intent"] == "help"
    assert body["proposals"] == []

    history = client.get(f"/api/resumes/{rid}/chat", headers=headers).json()
    assert len(history["chat"]) == 6
    assert [m["role"] for m in history["chat"]] == ["user", "assistant"] * 3
    detail = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    assert len(detail["chat"]) == 6
    assert detail["revision"] == resume["revision"]
    assert detail["content"] == resume["content"]

    r = client.post(f"/api/resumes/{rid}/chat", headers=headers, json={"message": ""})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "validation_error"
    r = client.post(f"/api/resumes/{rid}/chat", headers=headers, json={"message": "x" * 5000})
    assert r.status_code == 422


def test_chat_shorten_on_concise_resume_proposes_nothing(client):
    headers, _, _, resume = _setup(client, "chatshort")
    body = chat(client, headers, resume["id"], "shorten to one page")
    assert body["reply"]["intent"] == "shorten"
    assert body["proposals"] == []
    assert "concise" in body["reply"]["text"].lower()
    assert body["resume"]["revision"] == resume["revision"]
    assert body["resume"]["content"] == resume["content"]


def test_add_project_follow_up_choice_cancel_and_accept(client):
    headers, _, saved, resume = _setup(client, "chatproj", include_log_analyzer=True, include_certification=False)
    rid = resume["id"]
    profile = saved["profile"]
    kafka_pid = _project_id(profile, "Kafka Streams Lab")
    log_pid = _project_id(profile, "Log Analyzer")
    assert visible_project_names(resume["content"]) == ["Portfolio Site", "Expense Tracker"]

    body = chat(client, headers, rid, "add another project")
    assert body["reply"]["intent"] == "project_choice_question"
    assert body["proposals"] == []
    assert "Kafka Streams Lab" in body["reply"]["text"] and "Log Analyzer" in body["reply"]["text"]
    state = client.get(f"/api/resumes/{rid}/chat", headers=headers).json()
    assert state["awaiting_project_choice"] is True

    body = chat(client, headers, rid, "cancel")
    assert body["reply"]["intent"] == "project_choice_cancel"
    assert body["proposals"] == []
    assert client.get(f"/api/resumes/{rid}/chat", headers=headers).json()["awaiting_project_choice"] is False
    assert visible_project_names(client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]["content"]) == ["Portfolio Site", "Expense Tracker"]

    body = chat(client, headers, rid, "add another project")
    assert body["reply"]["intent"] == "project_choice_question"
    body = chat(client, headers, rid, "the first one")
    assert body["reply"]["intent"] == "project_choice"
    assert "Kafka Streams Lab" in body["reply"]["text"]
    proposals = body["proposals"]
    assert len(proposals) == 1
    prop = proposals[0]
    assert prop["kind"] == "ops" and prop["status"] == "pending"
    assert prop["ops"] == [{"op": "add_project", "project_id": kafka_pid}]
    assert prop["description"] == "Add project: Kafka Streams Lab"
    assert body["pending_count"] == 1
    assert client.get(f"/api/resumes/{rid}/chat", headers=headers).json()["awaiting_project_choice"] is False
    # Nothing changes until the suggestion is accepted.
    still = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    assert still["revision"] == resume["revision"]
    assert visible_project_names(still["content"]) == ["Portfolio Site", "Expense Tracker"]

    # Rejecting leaves the resume untouched.
    rejected = decide(client, headers, rid, accept=False)
    assert rejected["applied"] is False
    assert rejected["rejected"] == [prop["edit_id"]]
    assert rejected["accepted"] == []
    assert rejected["pending_count"] == 0
    still = client.get(f"/api/resumes/{rid}", headers=headers).json()["resume"]
    assert still["revision"] == resume["revision"]
    assert visible_project_names(still["content"]) == ["Portfolio Site", "Expense Tracker"]

    # Ask directly, accept, then verify the profile was not modified and undo works.
    body = chat(client, headers, rid, "add the kafka project")
    assert body["reply"]["intent"] == "add_project"
    assert len(body["proposals"]) == 1
    prop2 = body["proposals"][0]
    assert prop2["ops"] == [{"op": "add_project", "project_id": kafka_pid}]
    accepted = decide(client, headers, rid, accept=True)
    assert accepted["applied"] is True
    assert accepted["accepted"] == [prop2["edit_id"]]
    assert accepted["pending_count"] == 0
    after = accepted["resume"]
    assert after["revision"] == resume["revision"] + 1
    names = visible_project_names(after["content"])
    assert "Kafka Streams Lab" in names and len(names) == 3
    assert "Log Analyzer" not in names
    assert any(ref.startswith(f"project:{kafka_pid}:") for ref in after["evidence_used"])
    profile_after = client.get("/api/profile", headers=headers).json()
    assert profile_after["revision"] == 1
    assert client.get(f"/api/resumes/{rid}/chat", headers=headers).json()["pending_count"] == 0

    undone = client.post(f"/api/resumes/{rid}/undo", headers=headers).json()["resume"]
    assert visible_project_names(undone["content"]) == ["Portfolio Site", "Expense Tracker"]


def test_chat_skill_refusals_and_remove_add_skill(client):
    headers, _, saved, resume = _setup(client, "chatskill", include_certification=False)
    rid = resume["id"]
    assert "Rust" not in sections_by_id(resume["content"])["sec_skills"]["items"]

    body = chat(client, headers, rid, "add Rust to my skills")
    assert body["reply"]["intent"] == "add_skill"
    assert body["proposals"] == []
    assert "isn't documented" in body["reply"]["text"]
    assert "Rust" not in sections_by_id(body["resume"]["content"])["sec_skills"]["items"]

    body = chat(client, headers, rid, "add Python to my skills")
    assert body["reply"]["intent"] == "add_skill"
    assert body["proposals"] == []
    assert "already listed" in body["reply"]["text"]

    body = chat(client, headers, rid, "remove Go from my skills")
    assert body["reply"]["intent"] == "remove"
    assert len(body["proposals"]) == 1
    prop = body["proposals"][0]
    assert prop["ops"] == [{"op": "remove_skill", "skill": "Go"}]
    assert "not your profile" in body["reply"]["text"]
    # Not applied until accepted.
    assert "Go" in sections_by_id(body["resume"]["content"])["sec_skills"]["items"]
    body = decide(client, headers, rid, accept=True)
    assert body["applied"] is True
    assert "Go" not in sections_by_id(body["resume"]["content"])["sec_skills"]["items"]

    body = chat(client, headers, rid, "add Go to my skills")
    assert body["reply"]["intent"] == "add_skill"
    assert len(body["proposals"]) == 1
    assert body["proposals"][0]["ops"] == [{"op": "add_skill", "skill": "Go", "require_in_profile": True}]
    body = decide(client, headers, rid, accept=True)
    assert body["applied"] is True
    assert "Go" in sections_by_id(body["resume"]["content"])["sec_skills"]["items"]

    prof = client.get("/api/profile", headers=headers).json()
    assert prof["revision"] == 1
    assert {"Python", "Go", "Kafka"} <= {s["name"] for s in prof["profile"]["skills"]}


def test_chat_template_hide_move_and_partial_decisions(client):
    headers, _, _, resume = _setup(client, "chattmpl")
    rid = resume["id"]
    before_sections = copy.deepcopy(resume["content"]["sections"])

    body = chat(client, headers, rid, "use the modern template")
    assert body["reply"]["intent"] == "template"
    prop_tpl = body["proposals"][0]
    assert prop_tpl["kind"] == "template" and prop_tpl["template"] == "modern"
    assert prop_tpl["ops"] == []
    assert prop_tpl["status"] == "pending"
    assert "styling" in body["reply"]["text"]

    body = chat(client, headers, rid, "remove the certifications section")
    assert body["reply"]["intent"] == "remove"
    prop_hide = body["proposals"][0]
    assert prop_hide["kind"] == "ops"
    assert prop_hide["ops"] == [{"op": "set_section_hidden", "section_id": "sec_certifications", "hidden": True}]
    assert "profile keeps the information" in body["reply"]["text"]
    assert body["pending_count"] == 2

    # Accept only the template suggestion; the hide stays pending.
    d1 = decide(client, headers, rid, edit_ids=[prop_tpl["edit_id"]], accept=True)
    assert d1["applied"] is True
    assert d1["accepted"] == [prop_tpl["edit_id"]]
    assert d1["rejected"] == []
    assert d1["pending_count"] == 1
    assert d1["resume"]["template"] == "modern"
    assert d1["resume"]["content"]["template"] == "modern"
    assert d1["resume"]["content"]["sections"] == before_sections
    assert sections_by_id(d1["resume"]["content"])["sec_certifications"].get("hidden") is False

    d2 = decide(client, headers, rid, accept=True)
    assert d2["applied"] is True
    assert d2["accepted"] == [prop_hide["edit_id"]]
    assert d2["pending_count"] == 0
    assert sections_by_id(d2["resume"]["content"])["sec_certifications"].get("hidden") is True
    assert "Certified Scrum Master" not in d2["resume"]["text_preview"]
    assert d2["resume"]["template"] == "modern"
    assert client.get("/api/profile", headers=headers).json()["profile"]["certifications"]

    body = chat(client, headers, rid, "hide the certifications section")
    assert body["reply"]["intent"] == "remove"
    assert body["proposals"] == []
    assert "already hidden" in body["reply"]["text"]

    body = chat(client, headers, rid, "move skills to the top")
    assert body["reply"]["intent"] == "move"
    prop_move = body["proposals"][0]
    assert prop_move["ops"] == [{"op": "move_section", "section_id": "sec_skills", "position": 0}]
    body = decide(client, headers, rid, accept=True)
    assert body["applied"] is True
    assert body["resume"]["content"]["sections"][0]["id"] == "sec_skills"

    # Unknown suggestion ids are rejected cleanly.
    r = client.post(f"/api/resumes/{rid}/chat/proposals/decide", headers=headers, json={"accept": True, "edit_ids": ["edt_missing"]})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "proposal_not_found"


def test_chat_rewrite_summary_proposal_restores_generated_text(client):
    headers, _, _, resume = _setup(client, "chatregen", include_certification=False)
    rid = resume["id"]
    generated_summary = sections_by_id(resume["content"])["sec_summary"]["text"]

    body = chat(client, headers, rid, "rewrite my summary")
    assert body["reply"]["intent"] == "regenerate_section"
    assert body["proposals"] == []
    assert "already matches your profile" in body["reply"]["text"]

    r = client.post(f"/api/resumes/{rid}/edit", headers=headers, json={"ops": [{"op": "set_summary", "text": "Hand-written summary that diverges from the profile."}]})
    assert r.status_code == 200
    assert sections_by_id(r.json()["resume"]["content"])["sec_summary"]["text"] == "Hand-written summary that diverges from the profile."

    body = chat(client, headers, rid, "rewrite my summary")
    assert body["reply"]["intent"] == "regenerate_section"
    prop = body["proposals"][0]
    assert prop["kind"] == "regenerate_section"
    assert prop["section_id"] == "sec_summary"
    assert prop["ops"] == []
    assert body["proposals"][0]["status"] == "pending"

    body = decide(client, headers, rid, accept=True)
    assert body["applied"] is True
    assert body["accepted"] == [prop["edit_id"]]
    restored = sections_by_id(body["resume"]["content"])["sec_summary"]["text"]
    assert restored == generated_summary
    assert restored != "Hand-written summary that diverges from the profile."
    assert "no new information is added" in prop["description"].lower() or "rebuild" in prop["description"].lower()

    # A pending regenerate suggestion that would change nothing cannot be applied.
    body = chat(client, headers, rid, "shorten to one page")
    assert body["proposals"] == []
