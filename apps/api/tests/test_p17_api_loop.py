"""Actual FastAPI/SSE/SQLite integration; upstream stub is explicitly not real AI."""
import json
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import select

from app.db.models import TeachingActivityInstance, TeachingProgress, TeachingOperation
from app.services import classroom_service
from app.api.v1 import teaching
from app.services.teaching_state import TeachingStateMachine


def setup_model(monkeypatch, replies):
    model = SimpleNamespace(id=1, model_name="test-stub", base_url="http://127.0.0.1:9", api_key_cipher="")
    monkeypatch.setattr(classroom_service, "resolve_model", lambda *args: model)
    monkeypatch.setattr(classroom_service, "decrypt_model_key", lambda *args: "test-only")
    async def stream(**kwargs):
        yield replies.pop(0)
    monkeypatch.setattr(teaching, "stream_chat", stream)


def send(client, sid, action, content="", **kwargs):
    p = client.get(f"/api/v1/classroom/sessions/{sid}/teaching").json()["data"]
    response = client.post(f"/api/v1/classroom/sessions/{sid}/teaching/actions", json={
        "requestId": str(uuid4()), "expectedRevision": p["revision"], "action": action, "content": content, **kwargs,
    })
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return response, events


def mc_task():
    return {"instruction": "Read then select.", "question": "Which value is assigned?", "rubric": "Select A.", "hint": "Recall assignment.", "summary": "", "activity": {
        "type": "MULTIPLE_CHOICE", "title": "Assignment", "content": [{"kind": "code", "language": "python", "code": "x = 2"}],
        "interaction": {"inputKind": "CHOICE", "prompt": "Choose the value of x.", "payload": {"options": [{"id": "A", "label": "2"}, {"id": "B", "label": "3"}], "correctOptionIds": ["A"]}}, "evaluation": {"mode": "EXACT"}}}


def v2(db, seeded):
    p = TeachingStateMachine(db).ensure(seeded["session"].id)
    p.pipeline_version = 2
    p.current_stage = "UNDERSTAND"
    db.commit()
    return p.session_id


def test_sse_generation_submission_restore_and_activity_history(client, db, seeded, monkeypatch):
    sid = v2(db, seeded)
    replies = ["Introduce the goal.", "Explain assignment.", "Demonstrate x = 2.", json.dumps(mc_task())]
    setup_model(monkeypatch, replies)
    for action in ("START", "CONTINUE", "CONTINUE", "CONTINUE"):
        response, events = send(client, sid, action)
        assert response.status_code == 200 and events[-1].get("status") == "completed", events
    activity = events[-1]["teaching"]["currentActivity"]
    assert activity["activityType"] == "MULTIPLE_CHOICE"
    assert "correctOptionIds" not in activity["definition"]["interaction"]["payload"]
    response, events = send(client, sid, "ANSWER", "[A]", activityId=activity["id"] + 1000)
    assert response.status_code == 409
    response, events = send(client, sid, "ANSWER", "[A]", activityId=activity["id"])
    assert response.status_code == 200 and events[-1]["teaching"]["currentStage"] == "PRACTICE", events
    assert events[-1]["teaching"]["lastActivity"]["aiFeedback"]
    fresh = client.get(f"/api/v1/classroom/sessions/{sid}/teaching").json()["data"]
    assert fresh["currentActivity"] is None
    assert fresh["lastActivity"]["studentInput"] == "[A]"
    history = client.get(f"/api/v1/classroom/sessions/{sid}/teaching/activities").json()["data"]
    assert history[0]["status"] == "COMPLETED" and history[0]["result"]["evaluation"] == "CORRECT"
    assert not replies
    db.expire_all()
    stored = db.scalar(select(TeachingActivityInstance).where(TeachingActivityInstance.session_id == sid))
    assert json.loads(stored.definition_json)["interaction"]["payload"]["correctOptionIds"] == ["A"]
    assert json.loads(stored.definition_json)["knowledgePointId"] == seeded["point"].id


def test_invalid_v2_generation_is_visible_and_keeps_previous_activity(client, db, seeded, monkeypatch):
    sid = v2(db, seeded)
    bad = mc_task()
    bad["activity"] = {"type": "INVENTED"}
    replies = ["Understand", "Teach", "Demonstrate", json.dumps(mc_task()), json.dumps(bad)]
    setup_model(monkeypatch, replies)
    for action in ("START", "CONTINUE", "CONTINUE", "CONTINUE"):
        _, events = send(client, sid, action)
    old = events[-1]["teaching"]["currentActivity"]
    _, events = send(client, sid, "REGENERATE")
    assert "未推进" in events[-1]["message"]
    fresh = client.get(f"/api/v1/classroom/sessions/{sid}/teaching").json()["data"]
    assert fresh["currentStage"] == "INTERACT"
    assert fresh["currentActivity"]["id"] == old["id"]
    assert fresh["currentQuestion"]
    assert len(client.get(f"/api/v1/classroom/sessions/{sid}/teaching/activities").json()["data"]) == 1


def test_failed_first_activity_returns_to_previous_completed_v2_stage(client, db, seeded, monkeypatch):
    sid = v2(db, seeded)
    replies = ["Understand", "Teach", "Demonstrate", "not json"]
    setup_model(monkeypatch, replies)
    for action in ("START", "CONTINUE", "CONTINUE"):
        send(client, sid, action)
    _, events = send(client, sid, "CONTINUE")
    assert "message" in events[-1]
    fresh = client.get(f"/api/v1/classroom/sessions/{sid}/teaching").json()["data"]
    assert fresh["currentStage"] == "DEMONSTRATE"
    assert fresh["stageStatus"] == "COMPLETED"
    assert "INTERACT" not in fresh["completedStages"]
