"""P1.7 regressions: score integrity, strict generation and transactional persistence."""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError as SchemaError
from sqlalchemy import select

from app.core.response import ValidationError
from app.db.models import ChatMessage, TeachingActivityInstance, TeachingOperation
from app.schemas.teaching import TeachingAction, TeachingTask
from app.services import activities, activity_protocol as protocol, teaching_protocol
from app.services.teaching_state import TeachingStateMachine


def definition(kind="MULTIPLE_CHOICE", payload=None, mode="EXACT", input_kind="CHOICE"):
    return protocol.TeachingActivityDefinition.model_validate({
        "type": kind, "stage": "INTERACT", "knowledgePointId": 1,
        "title": "Task", "objective": "Objective",
        "interaction": {"inputKind": input_kind, "prompt": "Lesson", "payload": payload if payload is not None else {
            "options": [{"id": "A", "label": "Label"}, {"id": "B", "label": "Label"}], "correctOptionIds": ["A"]}},
        "evaluation": {"mode": mode, "criteria": [{"id": "c1", "description": "Evaluate actual response"}]},
    })


def test_selecting_every_option_is_not_correct():
    result = protocol.evaluate_deterministic(definition(), "[A,B]")
    assert result.verdict != "CORRECT"


@pytest.mark.parametrize("text", ["[A,Z]", "[A,A]", "[A] [B]"])
def test_invalid_choice_tokens_do_not_pass(text):
    assert protocol.evaluate_deterministic(definition(), text).verdict != "CORRECT"


@pytest.mark.parametrize("text,correct", [("2x + 3 = 7，所以 x = 9", False), ("答案：2\n过程：2x = 4，因此 x = 2", True), ("2", True), ("2 999", False), ("2e3", False)])
def test_calculation_uses_final_value_not_first_digit(text, correct):
    d = definition("CALCULATION", {"answer": "2", "tolerance": 0}, "NUMERIC", "CALCULATION")
    assert (protocol.evaluate_deterministic(d, text).verdict == "CORRECT") is correct


def test_numeric_zero_and_scientific_notation():
    assert protocol.evaluate_deterministic(definition("CALCULATION", {"answer": 0}, "NUMERIC", "CALCULATION"), "0").verdict == "CORRECT"
    assert protocol.evaluate_deterministic(definition("CALCULATION", {"answer": "1e3"}, "NUMERIC", "CALCULATION"), "1000").verdict == "CORRECT"


@pytest.mark.parametrize("payload", [
    {"options": [{"id": "A", "label": "Blank"}, {"id": "A", "label": "Blank"}], "correctOptionIds": ["A"]},
    {"options": [{"id": "A", "label": "Blank"}, {"id": "B", "label": "Blank"}], "correctOptionIds": ["C"]},
])
def test_schema_rejects_impossible_choice_answers(payload):
    with pytest.raises(SchemaError):
        definition(payload=payload)


@pytest.mark.parametrize("payload", [{"answer": "NaN"}, {"answer": "2", "tolerance": -1}, {"answer": "2", "tolerance": float("inf")}])
def test_schema_rejects_invalid_numeric_contract(payload):
    with pytest.raises(SchemaError):
        definition("CALCULATION", payload, "NUMERIC", "CALCULATION")


def test_order_must_be_permutation_and_submission_no_duplicates():
    items = [{"id": "1", "label": "Blank"}, {"id": "2", "label": "Blank"}]
    with pytest.raises(SchemaError):
        definition("STEP_ORDERING", {"items": items, "correctOrder": ["1"]}, "EXACT", "ORDER")
    d = definition("STEP_ORDERING", {"items": items, "correctOrder": ["1", "2"]}, "EXACT", "ORDER")
    assert protocol.evaluate_deterministic(d, "[1,1,2]").verdict != "CORRECT"


def test_exact_and_normalized_are_distinct():
    payload = {"blanks": [{"id": "b1", "label": "Blank", "acceptedAnswers": ["Hello"]}]}
    exact = definition("FILL_IN_BLANK", payload, "EXACT", "BLANKS")
    normal = definition("FILL_IN_BLANK", payload, "NORMALIZED", "BLANKS")
    assert protocol.evaluate_deterministic(exact, "hello").verdict != "CORRECT"
    assert protocol.evaluate_deterministic(normal, "hello").verdict == "CORRECT"


def test_image_diagram_reference_is_included():
    d = definition().model_copy(update={"content": [protocol.DiagramBlock(kind="diagram", format="image", payload="material://77")]})
    assert 77 in protocol.all_material_ids(d)


@pytest.mark.parametrize("target", ["//evil.test/img", "/api/v1/materials/99/content", "javascript:alert(1)", "data:image/svg+xml,test"])
def test_diagram_cannot_bypass_material_references(target):
    raw = definition().model_dump(by_alias=True)
    raw["content"] = [{"kind": "diagram", "format": "image", "payload": target}]
    with pytest.raises(SchemaError):
        protocol.TeachingActivityDefinition.model_validate(raw)


def task(activity=None):
    return TeachingTask(instruction="Read the example.", question="Select the correct option.", rubric="Judge the actual response.", hint="Recall the example.", activity=activity)


def test_v2_requires_structured_activity_but_v1_still_works(db, seeded):
    machine = TeachingStateMachine(db)
    progress = machine.ensure(seeded["session"].id)
    op = SimpleNamespace(kind="task", stage="CHECK", session_id=progress.session_id)
    assert teaching_protocol.parse_result(task().model_dump_json(), op, db)[0].activity is None
    progress.pipeline_version = 2
    db.commit()
    with pytest.raises(ValidationError):
        teaching_protocol.parse_result(task().model_dump_json(), op, db)


def test_verify_parser_has_operation_model_import(db, seeded):
    d = definition().model_dump(by_alias=True)
    op = SimpleNamespace(kind="task", stage="VERIFY", session_id=seeded["session"].id)
    assert teaching_protocol.parse_result(task(d).model_dump_json(), op, db)[0].activity["stage"] == "VERIFY"


def test_v2_rejects_reading_as_mastery_evidence(db, seeded):
    machine = TeachingStateMachine(db)
    progress = machine.ensure(seeded["session"].id)
    progress.pipeline_version = 2
    db.commit()
    raw = definition("TEXT_EXPLANATION", {}, "NONE", "REFLECTION").model_dump(by_alias=True)
    op = SimpleNamespace(kind="task", stage="VERIFY", session_id=progress.session_id)
    with pytest.raises(ValidationError):
        teaching_protocol.parse_result(task(raw).model_dump_json(), op, db)


def test_public_definition_never_exposes_stored_answers():
    d = definition().model_dump(by_alias=True)
    public = protocol.public_definition(d)
    assert "correctOptionIds" not in public["interaction"]["payload"]
    assert d["interaction"]["payload"]["correctOptionIds"] == ["A"]


def test_invalid_activity_does_not_commit_task_state(db, seeded):
    machine = TeachingStateMachine(db)
    sid = seeded["session"].id
    for action in ["START", "CONTINUE"]:
        p = machine.ensure(sid)
        op = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=p.revision, action=action), "test")
        machine.finish(op.id, "Lesson")
    p = machine.ensure(sid)
    op = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=p.revision, action="CONTINUE"), "test")
    bad = task({"type": "MULTIPLE_CHOICE"})
    with pytest.raises(ValidationError):
        machine.finish(op.id, "Invalid generated task", bad)
    machine.fail(op.id, "Select")
    db.expire_all()
    view = machine.view(machine.ensure(sid))
    assert not view["currentQuestion"]
    assert view["currentStage"] == "CHECK"
    assert not list(db.scalars(select(TeachingActivityInstance).where(TeachingActivityInstance.session_id == sid)))
    assert db.get(ChatMessage, op.assistant_message_id).status == "failed"


def test_hotspot_order_is_scored_as_sequence():
    d = definition("DIAGRAM_WALKTHROUGH", {"hotspots": [{"id": "a", "label": "input"}, {"id": "b", "label": "output"}], "correctOrder": ["b", "a"]}, "EXACT", "HOTSPOT_ORDER")
    assert protocol.evaluate_deterministic(d, "[b]、[a]").verdict == "CORRECT"
    assert protocol.evaluate_deterministic(d, "[a]、[b]").verdict != "CORRECT"


def test_open_activity_does_not_accept_fake_unique_answer():
    with pytest.raises(SchemaError):
        definition("SHORT_ANSWER", {"answer": "唯一答案"}, "RUBRIC_AI", "SHORT_TEXT")


def test_evaluation_failure_rolls_back_progress_and_answer(db, seeded, monkeypatch):
    from app.schemas.teaching import TeachingJudgment
    machine = TeachingStateMachine(db)
    sid = seeded["session"].id
    for action in ["START", "CONTINUE", "CONTINUE"]:
        p = machine.ensure(sid)
        op = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=p.revision, action=action), "test")
        machine.finish(op.id, "Lesson" if op.kind == "lesson" else "Task", task(definition().model_dump(by_alias=True)) if op.kind == "task" else None)
    view = machine.view(machine.ensure(sid))
    activity_id = view["currentActivity"]["id"]
    op = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=view["revision"], action="ANSWER", content="[A]", activity_id=activity_id), "test")
    def broken(*args, **kwargs):
        raise ValidationError("write failed")
    monkeypatch.setattr(activities, "record_evaluation", broken)
    result = TeachingJudgment(evaluation="CORRECT", reason="Correct", misconceptions=[], suggested_action="CONTINUE", feedback="Feedback", evidence_quote="[A]")
    with pytest.raises(ValidationError):
        machine.finish(op.id, "Feedback", result)
    machine.fail(op.id, "write failed")
    view = machine.view(machine.ensure(sid))
    assert view["currentStage"] == "CHECK"
    assert view["currentActivity"]["id"] == activity_id
    assert view["currentActivity"]["result"] is None
    assert view["currentActivity"]["status"] == "ACTIVE"

@pytest.mark.parametrize("mode", ["NONE", "MANUAL", "EXACT"])
def test_legacy_invalid_definition_cannot_fall_back_to_model_mastery(db, seeded, mode):
    machine = TeachingStateMachine(db)
    sid = seeded["session"].id
    for action in ("START", "CONTINUE", "CONTINUE"):
        progress = machine.ensure(sid)
        operation = machine.begin(sid, TeachingAction(
            request_id=uuid4(), expected_revision=progress.revision, action=action,
        ), "test")
        machine.finish(operation.id, "Lesson" if operation.kind == "lesson" else "Task",
                       task(definition().model_dump(by_alias=True)) if operation.kind == "task" else None)
    progress = machine.ensure(sid)
    instance = db.scalar(select(TeachingActivityInstance).where(TeachingActivityInstance.session_id == sid))
    legacy = definition().model_dump(by_alias=True)
    legacy.update(type="DIAGRAM_WALKTHROUGH", stage="VERIFY")
    legacy["interaction"] = {"inputKind": "HOTSPOT_ORDER", "prompt": "Read this demonstration.", "payload": {}}
    legacy["evaluation"]["mode"] = mode
    instance.definition_json = json.dumps(legacy)
    progress.current_stage = "VERIFY"
    progress.stage_status = "WAITING_USER"
    db.commit()
    # Preserve readability and allow regeneration; malformed stored activities must not become free-text exams.
    assert machine.view(progress)["currentActivity"]["id"] == instance.id
    with pytest.raises(ValidationError):
        machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=progress.revision,
                                         action="ANSWER", content="I have read it.", activity_id=instance.id), "test")
    db.expire_all()
    assert machine.ensure(sid).verification_result != "PASSED"


def test_missing_activity_still_allows_legacy_text_evaluation(db, seeded):
    assert activities.definition_for_question(db, seeded["session"].id, None) is None


def test_fail_persists_terminal_status_when_side_record_sync_fails(db, seeded, monkeypatch):
    machine = TeachingStateMachine(db)
    sid = seeded["session"].id
    progress = machine.ensure(sid)
    stage = progress.current_stage
    operation = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=progress.revision, action="START"), "test")
    operation_id, message_id = operation.id, operation.assistant_message_id

    def broken_sync(row):
        row.current_stage = "BROKEN"
        db.flush()
        raise RuntimeError("side record sync unavailable")

    monkeypatch.setattr(machine, "_sync_side_records", broken_sync)
    machine.fail(operation_id, "upstream failed")
    db.expire_all()
    operation = db.get(TeachingOperation, operation_id)
    message = db.get(ChatMessage, message_id)
    progress = machine.ensure(sid)
    assert operation.status == "failed"
    assert operation.ended_at is not None
    assert message.status == "failed" and message.error_message == "upstream failed"
    assert progress.stage_status == "BLOCKED"
    assert progress.current_stage == stage
    assert progress.error_message == "upstream failed"


def test_choice_id_takes_precedence_over_another_label():
    d = definition(payload={"options": [{"id": "1", "label": "2"}, {"id": "2", "label": "3"}], "correctOptionIds": ["1"]})
    assert protocol.evaluate_deterministic(d, "[2]").verdict == "INCORRECT"
    assert protocol.evaluate_deterministic(d, "[1]").verdict == "CORRECT"


def test_order_id_takes_precedence_over_another_label():
    d = definition("STEP_ORDERING", {"items": [{"id": "1", "label": "2"}, {"id": "2", "label": "3"}], "correctOrder": ["1", "2"]}, "EXACT", "ORDER")
    assert protocol.evaluate_deterministic(d, "[1] [2]").verdict == "CORRECT"


def test_duplicate_blank_labels_consume_distinct_answers():
    d = definition("FILL_IN_BLANK", {"blanks": [
        {"id": "b1", "label": "Blank", "acceptedAnswers": ["was"]},
        {"id": "b2", "label": "Blank", "acceptedAnswers": ["was"]},
    ]}, "NORMALIZED", "BLANKS")
    assert protocol.evaluate_deterministic(d, "Blank: was; Blank: were").verdict != "CORRECT"
    assert protocol.evaluate_deterministic(d, "Blank: was; Blank: was").verdict == "CORRECT"
    assert protocol.evaluate_deterministic(d, "Blank: was").verdict != "CORRECT"


@pytest.mark.parametrize("key", ["correct_option_ids", "accepted_answers", "correct_order", "expected_output", "correct_answer"])
def test_public_projection_redacts_answer_aliases_recursively(key):
    raw = definition().model_dump(by_alias=True)
    raw["interaction"]["payload"][key] = ["A"]
    raw["interaction"]["payload"]["nested"] = {key: "answer"}
    public = protocol.public_definition(raw)
    assert key not in json.dumps(public)


def test_numeric_contract_rejects_every_non_numeric_reference():
    with pytest.raises(SchemaError):
        definition("CALCULATION", {"acceptedAnswers": ["2", "nonsense"]}, "NUMERIC", "CALCULATION")
    d = definition("CALCULATION", {"acceptedAnswers": ["2", "3"]}, "NUMERIC", "CALCULATION")
    assert protocol.evaluate_deterministic(d, "nonsense").verdict == "INCORRECT"
    assert protocol.evaluate_deterministic(d, "3").verdict == "CORRECT"


def test_failed_verify_regeneration_preserves_independent_hint_count(db, seeded):
    machine = TeachingStateMachine(db)
    sid = seeded["session"].id
    progress = machine.ensure(sid)
    progress.pipeline_version = 2
    progress.current_stage = "VERIFY"
    progress.stage_status = "PENDING"
    db.commit()
    operation = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=progress.revision, action="START"), "test")
    machine.finish(operation.id, "Task", task(definition().model_dump(by_alias=True)))
    progress = machine.ensure(sid)
    before = (progress.hint_count, progress.verify_hint_count, progress.question_message_id)
    operation = machine.begin(sid, TeachingAction(request_id=uuid4(), expected_revision=progress.revision, action="REGENERATE"), "test")
    machine.fail(operation.id, "invalid task JSON")
    db.expire_all()
    progress = machine.ensure(sid)
    assert (progress.hint_count, progress.verify_hint_count, progress.question_message_id) == before


@pytest.mark.parametrize("raw_order", [["1", "2"], "1,2"])
def test_strict_order_generation_preserves_ids_when_labels_collide(raw_order):
    raw = definition("STEP_ORDERING", {
        "items": [{"id": "1", "label": "2"}, {"id": "2", "label": "3"}],
        "correctOrder": ["1", "2"],
    }, "EXACT", "ORDER").model_dump(by_alias=True)
    raw["interaction"]["payload"]["correctOrder"] = raw_order
    built, warnings = protocol.build_definition_from_task(
        task=task(raw), stage="INTERACT", knowledge_point_id=1, strict=True,
    )
    assert built.type == "STEP_ORDERING"
    assert built.interaction.payload["correctOrder"] == ["1", "2"]
    assert not warnings
    assert protocol.evaluate_deterministic(built, "[1] [2]").verdict == "CORRECT"
