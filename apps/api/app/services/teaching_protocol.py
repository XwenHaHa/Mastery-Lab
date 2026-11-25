import json
import re

from pydantic import ValidationError as SchemaError
from sqlalchemy import select

from ..core.response import ValidationError
from ..db.models import TeachingOperation, TeachingProgress
from . import activity_protocol, classroom_service, material_library

from ..schemas.teaching import TeachingJudgment, TeachingTask


def build_messages(db, row, progress, operation, content):
    """兼容入口：P1.4 起提示词统一由 prompt_assembler 组装。"""
    from .prompt_assembler import teaching_messages

    return teaching_messages(db, row, progress, operation, content)


def parse_result(text, operation, db):
    raw = text.strip()
    if raw.startswith('```') and raw.endswith('```'):
        raw = re.sub(r'^```(?:json)?\s*', '', raw)[:-3].strip()
    try:
        if operation.kind == "task":
            result = TeachingTask.model_validate_json(raw)
            # P1.7-B：只约束 question 本身；instruction 中的反问/设问不算多题。
            if result.question.count('?') + result.question.count('？') > 1 or re.search(r'(?:^|\n)\s*(?:2[.、)]|二[、.])', result.question):
                raise ValueError("multiple questions")
            if operation.stage == "VERIFY":
                previous = db.scalars(select(TeachingOperation).where(TeachingOperation.session_id == operation.session_id, TeachingOperation.kind == 'task', TeachingOperation.status == 'completed')).all()
                normalize = lambda value: re.sub(r'\W+', '', value).casefold()
                if any(normalize(json.loads(item.result_json).get('question', '')) == normalize(result.question) for item in previous):
                    raise ValueError("repeated verification question")
            progress = db.get(TeachingProgress, operation.session_id)
            if result.activity is not None or (progress is not None and progress.pipeline_version >= 2):
                row = classroom_service.get_session_row(db, operation.session_id)
                course, _chapter, point = classroom_service.load_entities_for_row(db, row)
                definition, _ = activity_protocol.build_definition_from_task(
                    task=result, stage=operation.stage, knowledge_point_id=point.id,
                    point_title=point.title,
                    allowed_material_ids=material_library.material_ids_for_course(db, course.id),
                    strict=True,
                )
                if definition.evaluation.mode in ("NONE", "MANUAL") or definition.interaction.input_kind in ("NONE", "AUDIO_RESPONSE"):
                    raise ValueError("此活动不能用于当前阶段的掌握验证")
                if not definition.applicable or definition.type == "PRACTICAL_TASK":
                    raise ValueError("不可用活动不能进入学生待答状态")
                required_kind = {"IMAGE_ANALYSIS": "image", "DIAGRAM_WALKTHROUGH": "image", "AUDIO_EXERCISE": "audio", "VIDEO_ANALYSIS": "video"}.get(definition.type)
                if required_kind:
                    ids = set(activity_protocol.all_material_ids(definition))
                    available = [item for item in material_library.list_assets(db, course.id) if item.id in ids and item.kind == required_kind]
                    if not available:
                        raise ValueError("该活动需要当前课程已上传的对应素材")
                result.activity = definition.model_dump(by_alias=True)
            return result, f"{result.instruction}\n\n{result.question}"
        result = TeachingJudgment.model_validate_json(raw)
        return result, result.feedback
    except (SchemaError, ValueError, TypeError):
        raise ValidationError("模型返回的教学结构无效，本阶段未推进，请重试或切换模型") from None
