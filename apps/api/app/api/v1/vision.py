from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import Field
from ...schemas.base import CamelModel
from sqlalchemy.orm import Session

from ...core.response import ApiResponse, AppError, success
from ...services import vision_analysis
from ..deps import db_session

router = APIRouter(tags=["vision"])


class VisionAnalyzeRequest(CamelModel):
    model_config_id: int = Field(gt=0)
    prompt: str = Field(default="", max_length=4000)
    force: bool = False


@router.post("/courses/{course_id}/materials/{material_id}/vision", response_model=ApiResponse[dict], summary="理解课程图片")
async def analyze_course_image(course_id: int, material_id: int, body: VisionAnalyzeRequest, session: Session = Depends(db_session)) -> ApiResponse:
    try:
        result = await vision_analysis.analyze_material(
            session, course_id=course_id, material_id=material_id,
            model_config_id=body.model_config_id, prompt=body.prompt, force=body.force,
        )
    except ValueError as exc:
        raise AppError(str(exc), code=2101, status_code=422) from exc
    except RuntimeError as exc:
        raise AppError(str(exc), code=2102, status_code=502) from exc
    except Exception as exc:
        from ...services.materials import MaterialError
        if isinstance(exc, MaterialError):
            raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
        raise
    return success(result, message="图片理解完成")

class SourceVisionRequest(VisionAnalyzeRequest):
    material_id: int = Field(gt=0)


@router.get("/courses/{course_id}/knowledge-points/{point_id}/source-vision", response_model=ApiResponse[list[dict]])
def get_source_vision(course_id: int, point_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    from ...services import classroom_service, source_vision
    course, _chapter, point = classroom_service.load_entities(session, course_id, point_id)
    return success(source_vision.linked_analyses(course, point))


@router.post("/courses/{course_id}/knowledge-points/{point_id}/source-vision", response_model=ApiResponse[dict])
async def analyze_source_page(course_id: int, point_id: int, body: SourceVisionRequest, session: Session = Depends(db_session)) -> ApiResponse:
    from ...services import source_vision
    from ...services.materials import MaterialError
    try:
        result = await source_vision.analyze_page(session, course_id, point_id, material_id=body.material_id,
            model_config_id=body.model_config_id, prompt=body.prompt, force=body.force)
    except ValueError as exc:
        raise AppError(str(exc), code=2101, status_code=422) from exc
    except RuntimeError as exc:
        raise AppError(str(exc), code=2102, status_code=502) from exc
    except MaterialError as exc:
        raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
    return success(result, message="原页分析已加入此知识点的后续教学上下文")
