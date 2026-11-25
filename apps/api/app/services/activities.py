"""教学活动实例生成、评价与只读投影（P1.7）。

原则：保留历史活动；同一活动保存最后一次评价，消息/操作历史另存。
- v1 五字段兼容适配，v2 要求严格结构化活动；
- 评价时把结果写回同一条实例；
- P1.6-E 起教学状态只读当前活动，供前端通用活动渲染器展示；
- 活动与教学状态在同一事务写入，任一失败必须回滚；历史活动不删除。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.response import ValidationError
from ..db.models import ChatMessage, TeachingActivityInstance, TeachingOperation, TeachingProgress
from ..schemas.teaching import TeachingJudgment, TeachingTask
from . import activity_protocol, classroom_service, material_library

logger = logging.getLogger(__name__)

STATUS_ACTIVE = "ACTIVE"
STATUS_WAITING = "WAITING_EVALUATION"
STATUS_COMPLETED = "COMPLETED"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _entities(db: Session, progress: TeachingProgress):
    row = classroom_service.get_session_row(db, progress.session_id)
    course, _chapter, point = classroom_service.load_entities_for_row(db, row)
    return course, point


def record_task(
    db: Session,
    *,
    progress: TeachingProgress,
    operation: TeachingOperation,
    task: TeachingTask,
) -> TeachingActivityInstance | None:
    """活动写入是教学事务的一部分；失败不得推进状态。"""
    try:
        course, point = _entities(db, progress)
        definition, warnings = activity_protocol.build_definition_from_task(
            task=task,
            stage=operation.stage,
            knowledge_point_id=point.id,
            point_title=point.title,
            allowed_material_ids=material_library.material_ids_for_course(db, course.id),
            strict=task.activity is not None or progress.pipeline_version >= 2,
        )
        definition.source = [activity_protocol.SourceRef(
            course_file=(course.source_file or "")[:400], section_path=point.title[:400],
        )]
        if warnings:
            logger.warning(
                "教学活动已降级或清洗 session=%s operation=%s: %s",
                progress.session_id,
                operation.id,
                "；".join(warnings),
            )
        instance = TeachingActivityInstance(
            session_id=progress.session_id,
            course_id=course.id,
            knowledge_point_id=point.id,
            operation_id=operation.id,
            prompt_message_id=operation.assistant_message_id,
            stage=operation.stage,
            activity_type=definition.type,
            schema_version=definition.schema_version,
            status=STATUS_ACTIVE,
            attempt_no=1,
            hint_count=progress.verify_hint_count if operation.stage == "VERIFY" else progress.hint_count,
            definition_json=definition.model_dump_json(by_alias=True),
            started_at=_now(),
        )
        with db.begin_nested():
            db.add(instance)
            db.flush()
        return instance
    except Exception:  # noqa: BLE001 - 活动写入失败必须让调用者回滚整个教学事务
        # The caller's transaction must roll back progress, message and activity together.
        raise ValidationError("教学活动校验或保存失败，本阶段未完成，请重新生成") from None


def record_evaluation(
    db: Session,
    *,
    progress: TeachingProgress,
    operation: TeachingOperation,
    judgment: TeachingJudgment,
) -> TeachingActivityInstance | None:
    """把评价结果写回对应活动实例；找不到实例时静默跳过。"""
    if operation.question_message_id is None:
        return None
    try:
        instance = db.scalars(
            select(TeachingActivityInstance)
            .where(
                TeachingActivityInstance.session_id == progress.session_id,
                TeachingActivityInstance.prompt_message_id == operation.question_message_id,
            )
            .order_by(TeachingActivityInstance.id.desc())
        ).first()
        if instance is None:
            return None
        answer = db.get(ChatMessage, operation.user_message_id) if operation.user_message_id else None
        passed = judgment.evaluation in ("CORRECT", "PASSED")
        result_data = judgment.model_dump()
        definition = definition_for_question(db, progress.session_id, operation.question_message_id)
        deterministic = activity_protocol.evaluate_deterministic(definition, answer.content if answer else "") if definition else None
        if deterministic is not None:
            result_data.update(deterministic.model_dump(by_alias=True))
            result_data["evaluatedBy"] = "server"
        else:
            result_data["evaluatedBy"] = "model"
        # Final server judgment is authoritative (evidence/hints can override a suggestion).
        result_data["verdict"] = judgment.evaluation
        result_data["feedback"] = judgment.feedback
        with db.begin_nested():
            if instance.answer_message_id is not None and instance.answer_message_id != operation.user_message_id:
                instance.attempt_no += 1
            instance.status = STATUS_COMPLETED if passed else STATUS_ACTIVE
            instance.student_input = (answer.content if answer else "")[:8000]
            instance.result_json = json.dumps(result_data, ensure_ascii=False)
            instance.ai_feedback = judgment.feedback[:6000]
            instance.hint_count = progress.verify_hint_count if operation.stage == "VERIFY" else progress.hint_count
            instance.answer_message_id = operation.user_message_id
            if passed:
                instance.completed_at = _now()
            instance.updated_at = _now()
            db.flush()
        return instance
    except Exception:  # noqa: BLE001
        raise ValidationError("活动评价保存失败，本阶段未推进，请重试") from None


def _instance_for_question(
    db: Session, session_id: int, question_message_id: int | None
) -> TeachingActivityInstance | None:
    if not question_message_id:
        return None
    return db.scalars(
        select(TeachingActivityInstance)
        .where(
            TeachingActivityInstance.session_id == session_id,
            TeachingActivityInstance.prompt_message_id == question_message_id,
        )
        .order_by(TeachingActivityInstance.id.desc())
    ).first()


def activity_type_for_question(
    db: Session, session_id: int, question_message_id: int | None
) -> str | None:
    try:
        instance = _instance_for_question(db, session_id, question_message_id)
        return instance.activity_type if instance is not None else None
    except Exception:  # noqa: BLE001
        logger.exception("读取活动类型失败 session=%s", session_id)
        return None


def instance_payload(db: Session, instance: TeachingActivityInstance) -> dict:
    raw = json.loads(instance.definition_json or "{}")
    # Read old schema-1 definitions without re-validating stricter new generation rules.
    def ids(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("materialId", "material_id") and isinstance(item, int):
                    yield item
                yield from ids(item)
        elif isinstance(value, list):
            for item in value:
                yield from ids(item)
        elif isinstance(value, str):
            import re
            yield from (int(i) for i in re.findall(r"material://([1-9][0-9]*)", value))
    return {
        "id": instance.id, "activityType": instance.activity_type,
        "stage": instance.stage, "status": instance.status,
        "attemptNo": instance.attempt_no, "hintCount": instance.hint_count,
        "definition": activity_protocol.public_definition(raw),
        "materials": material_library.resolve_material_refs(db, list(ids(raw)), instance.course_id),
        "studentInput": instance.student_input,
        "result": (json.loads(instance.result_json or "{}") or None),
        "aiFeedback": instance.ai_feedback,
    }


def current_activity_payload(db: Session, progress: TeachingProgress) -> dict | None:
    instance = _instance_for_question(db, progress.session_id, progress.question_message_id)
    return instance_payload(db, instance) if instance else None


def history_payload(db: Session, session_id: int, limit: int = 100) -> list[dict]:
    instances = db.scalars(select(TeachingActivityInstance).where(
        TeachingActivityInstance.session_id == session_id
    ).order_by(TeachingActivityInstance.id.desc()).limit(limit)).all()
    return [instance_payload(db, item) for item in reversed(instances)]


def last_activity_payload(db: Session, progress: TeachingProgress) -> dict | None:
    items = history_payload(db, progress.session_id, limit=1)
    return items[0] if items else None


def definition_for_question(
    db: Session, session_id: int, question_message_id: int | None
) -> activity_protocol.TeachingActivityDefinition | None:
    """读取某条待答问题对应的活动定义，供服务端确定性评价使用。"""
    instance = _instance_for_question(db, session_id, question_message_id)
    if instance is None:
        return None
    try:
        return activity_protocol.TeachingActivityDefinition.model_validate(
            json.loads(instance.definition_json or "{}")
        )
    except Exception:  # noqa: BLE001 - 历史仍可读，但不能把无效活动静默变成模型考试
        logger.warning("旧活动定义无法按新契约解析 session=%s instance=%s", session_id, instance.id)
        raise ValidationError("当前活动定义不支持安全评价，请让老师重新生成；历史内容已保留") from None


def current_definition(
    db: Session, progress: TeachingProgress
) -> activity_protocol.TeachingActivityDefinition | None:
    return definition_for_question(
        db, progress.session_id, getattr(progress, "question_message_id", None)
    )


def audit_payload(instance: TeachingActivityInstance) -> dict:
    """只读视图，供后续调试或回放；本阶段不接入 API。"""
    return {
        "id": instance.id,
        "sessionId": instance.session_id,
        "stage": instance.stage,
        "activityType": instance.activity_type,
        "status": instance.status,
        "attemptNo": instance.attempt_no,
        "hintCount": instance.hint_count,
        "definition": json.loads(instance.definition_json or "{}"),
        "studentInput": instance.student_input,
        "result": json.loads(instance.result_json or "{}"),
        "aiFeedback": instance.ai_feedback,
    }
