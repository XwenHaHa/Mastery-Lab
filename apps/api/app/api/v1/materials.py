"""Course-scoped material API; legacy URLs require an explicit course_id query."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ...core.response import ApiResponse, AppError, success
from ...services import material_library
from ...services.materials import MaterialError
from ..deps import db_session

router = APIRouter(tags=["materials"])


class CaptionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    caption: str = Field(max_length=2000)


def _rethrow(exc: MaterialError) -> AppError:
    return AppError(exc.message, code=exc.code, status_code=exc.status_code)


@router.post(
    "/courses/{course_id}/materials",
    response_model=ApiResponse[dict],
    status_code=status.HTTP_201_CREATED,
    summary="上传课程素材（图片/音频/视频）",
)
async def upload_asset(
    course_id: int,
    file: UploadFile = File(..., description="PNG/JPEG/GIF/WebP、MP3/WAV/OGG/M4A、MP4/WebM"),
    caption: str = Form(default="", max_length=2000),
    session: Session = Depends(db_session),
) -> ApiResponse:
    try:
        material = await material_library.save_asset(session, course_id=course_id, upload=file, caption=caption)
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    return success(material_library.payload(material), message="素材已上传")


@router.get("/courses/{course_id}/materials", response_model=ApiResponse[list[dict]], summary="课程素材列表")
def list_assets(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    try:
        items = material_library.list_assets(session, course_id)
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    return success([material_library.payload(item) for item in items])


@router.get("/materials/{material_id}", response_model=ApiResponse[dict], deprecated=True, summary="素材元数据（必须提供 course_id）")
@router.get("/courses/{course_id}/materials/{material_id}", response_model=ApiResponse[dict], summary="课程素材元数据")
def get_asset(material_id: int, course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    try:
        material = material_library.get_asset(session, material_id, course_id=course_id)
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    return success(material_library.payload(material))


@router.get("/materials/{material_id}/content", deprecated=True, summary="读取素材（必须提供 course_id）")
@router.get("/courses/{course_id}/materials/{material_id}/content", summary="读取当前课程素材文件")
def asset_content(material_id: int, course_id: int, session: Session = Depends(db_session)) -> FileResponse:
    try:
        material = material_library.get_asset(session, material_id, course_id=course_id)
        path = material_library.absolute_path(material.relative_path, course_id=course_id)
        # Derive a safe MIME from the validated extension, even for legacy rows.
        _, mime_type, _ = material_library.ALLOWED[path.suffix.lower()]
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    return FileResponse(
        path,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{material.id}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.patch("/courses/{course_id}/materials/{material_id}", response_model=ApiResponse[dict], summary="修改课程素材说明")
def update_caption(material_id: int, course_id: int, body: CaptionUpdate, session: Session = Depends(db_session)) -> ApiResponse:
    try:
        material = material_library.update_caption(session, material_id, course_id=course_id, caption=body.caption)
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    return success(material_library.payload(material), message="素材说明已更新")


@router.delete("/materials/{material_id}", response_model=ApiResponse[None], deprecated=True, summary="删除素材（必须提供 course_id）")
@router.delete("/courses/{course_id}/materials/{material_id}", response_model=ApiResponse[None], summary="删除课程素材")
def delete_asset(material_id: int, course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    try:
        material_library.delete_asset(session, material_id, course_id=course_id)
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    return success(message="素材已删除")
