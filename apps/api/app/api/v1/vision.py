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