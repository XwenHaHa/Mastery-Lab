"""课程、章节、知识点与学习状态接口（P1.1 建，P1.2 补齐管理能力）。

路径分两类，指向同一批服务函数：

1. 课程内路径（P1.2 前端使用）：`/courses/{course_id}/chapters/{chapter_id}`，
   服务层会校验被操作的章节/知识点确实属于该课程，防止拿过期 ID 改到别的课程；
2. 扁平路径（P1.1 导入预览页使用，继续保留）：`/chapters/{chapter_id}`、`/knowledge-points/{point_id}`，
   路径里没有课程 ID，因此没有跨课程歧义。

所有接口沿用统一响应外壳 `{code, message, data}`。
"""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ...core.response import ApiResponse, AppError, success
from ...schemas.pdf_pages import PdfPageSelection
from ...schemas.course import (
    ChapterCreate,
    ChapterOut,
    ChapterReorderRequest,
    ChapterUpdate,
    CourseDetail,
    CourseProgress,
    CourseSummary,
    CourseUpdate,
    KnowledgePointCreate,
    KnowledgePointDetail,
    KnowledgePointSummary,
    KnowledgePointUpdate,
    PointReorderRequest,
    PointStatusUpdate,
    ReorderRequest,
)
from ...schemas.source_document import SourceDocumentPreview
from ...schemas.web_import import WebImportRequest
from ...services import course_service
from ...services.materials import MaterialError, SavedMaterial, _store_material, delete_material_files, parse_material, save_material
from ...services.web_fetcher import fetch_image, fetch_url
from ...services.web_parser import WebImportError, parse_web_html
from ..deps import db_session

router = APIRouter(prefix="/courses", tags=["courses"])
node_router = APIRouter(tags=["courses"])


def _rethrow(exc: MaterialError) -> AppError:
    return AppError(exc.message, code=exc.code, status_code=exc.status_code)


# ------------------------------------------------------------------ 课程

@router.get("", response_model=ApiResponse[list[CourseSummary]], summary="课程列表（可搜索、可排序）")
def list_courses(
    course_status: str = Query(default="active", alias="status", pattern="^(active|draft)$"),
    q: str | None = Query(default=None, max_length=120, description="按课程名/简介/教材名搜索"),
    sort: str = Query(default="updated", pattern="^(updated|created|studied)$", description="updated=最近更新，created=创建时间，studied=最近学习"),
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.list_courses(session, status=course_status, q=q, sort=sort))


@router.post(
    "/upload",
    response_model=ApiResponse[CourseDetail],
    status_code=status.HTTP_201_CREATED,
    summary="上传教材并解析为课程草稿（需要用户确认才创建正式课程）",
)
async def upload_material(
    file: UploadFile = File(..., description="Markdown(.md/.markdown/.txt)、PDF(.pdf)、Word(.docx) 或 PowerPoint(.pptx)"),
    session: Session = Depends(db_session),
) -> ApiResponse:
    try:
        saved = await save_material(file)
        # One awaited worker owns parsing AND all Session use. Never dispatch
        # concurrent tasks sharing a Session or block the async event loop.
        detail = await run_in_threadpool(_import_saved, session, saved)
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    except Exception as exc:
        # Do not expose SQLite errors, absolute paths, XML or raw parser traces.
        raise AppError("教材导入失败，请检查文件内容、磁盘空间及写入权限后重试", code=1016, status_code=500) from exc
    return success(detail, message="解析完成，请确认课程结构")


def _import_saved(session: Session, saved: SavedMaterial) -> CourseDetail:
    try:
        parsed = parse_material(saved)
    except BaseException:
        delete_material_files(saved.relative_path)
        raise
    # create_draft owns rollback and cleanup once persistence has started.
    return course_service.create_draft(session, saved, parsed)


@router.post(
    "/import-url",
    response_model=ApiResponse[CourseDetail],
    status_code=status.HTTP_201_CREATED,
    summary="抓取并解析单个公开网页，创建待确认课程草稿",
)
async def import_web_url(payload: WebImportRequest, session: Session = Depends(db_session)) -> ApiResponse:
    fetched_at = datetime.now(timezone.utc).isoformat()
    try:
        response = await run_in_threadpool(fetch_url, payload.url)
        parsed = await run_in_threadpool(
            lambda: parse_web_html(
                response.content, original_url=payload.url, final_url=response.url,
                fetched_at=fetched_at, status_code=response.status_code,
                headers=response.headers, image_fetcher=fetch_image,
            )
        )
        host = urlsplit(payload.url).hostname or "web-page"
        display_name = f"{host[:80]} 网页"
        saved = await run_in_threadpool(
            _store_material, response.content, f"{host[:80]}.html", ".html", "web"
        )
        parsed.source_document["source_name"] = display_name
        detail = await run_in_threadpool(course_service.create_draft, session, saved, parsed)
    except WebImportError as exc:
        raise AppError(exc.message, code=1018, status_code=exc.status_code) from exc
    except MaterialError as exc:
        raise _rethrow(exc) from exc
    except Exception as exc:
        raise AppError("网页导入失败，请确认页面可公开访问后重试", code=1019, status_code=500) from exc
    return success(detail, message="网页解析完成，请确认课程结构")

@router.get("/{course_id}/diagrams", summary="Read extracted course diagrams")
def list_course_diagrams(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.list_diagrams(session, course_id))


@router.get(
    "/{course_id}/source-document", response_model=ApiResponse[SourceDocumentPreview],
    summary="分页读取教材结构化来源（旧教材返回 available=false）",
)
def get_source_document(
    course_id: int,
    point_id: int | None = Query(default=None, alias="pointId", ge=1),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    page_number: int | None = Query(default=None, alias="pageNumber", ge=1),
    teaching_only: bool = Query(default=False, alias="teachingOnly"),
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.get_source_document(session, course_id, point_id=point_id, offset=offset, limit=limit, page_number=page_number, teaching_only=teaching_only))


@router.get("/{course_id}", response_model=ApiResponse[CourseDetail], summary="课程详情（含章节与知识点目录）")
def get_course(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.get_detail(session, course_id))


@router.patch("/{course_id}", response_model=ApiResponse[CourseDetail], summary="修改课程名称/简介/图标")
def update_course(
    course_id: int,
    payload: CourseUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.update_course(session, course_id, payload), message="已保存")


@router.post("/{course_id}/confirm", response_model=ApiResponse[CourseDetail], summary="确认创建正式课程")
def confirm_course(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.confirm_course(session, course_id), message="课程已创建")


@router.delete(
    "/{course_id}",
    response_model=ApiResponse[None],
    summary="删除课程（连同章节、知识点、学习状态与教材文件）",
)
def delete_course(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    course_service.delete_course(session, course_id)
    return success(message="课程已删除")


@router.get("/{course_id}/progress", response_model=ApiResponse[CourseProgress], summary="课程学习进度（总览 + 分章节 + 最近学习）")
def get_progress(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.course_progress(session, course_id))


# ------------------------------------------------------------------ 章节

@router.get("/{course_id}/chapters", response_model=ApiResponse[list[ChapterOut]], summary="获取课程章节（含知识点）")
def list_chapters(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.list_chapters(session, course_id))


@router.post("/{course_id}/chapters", response_model=ApiResponse[CourseDetail], summary="新增章节")
def add_chapter(
    course_id: int,
    payload: ChapterCreate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.add_chapter(session, course_id, payload), message="章节已添加")


# 注意：reorder 必须声明在 /{chapter_id} 之前，否则 "reorder" 会被当成 chapter_id 解析失败
@router.patch("/{course_id}/chapters/reorder", response_model=ApiResponse[CourseDetail], summary="调整章节顺序")
def reorder_chapters(
    course_id: int,
    payload: ChapterReorderRequest,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.reorder_chapters(session, course_id, payload.ids), message="顺序已更新")


@router.patch("/{course_id}/chapters/{chapter_id}", response_model=ApiResponse[CourseDetail], summary="修改章节")
def update_chapter(
    course_id: int,
    chapter_id: int,
    payload: ChapterUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(
        course_service.update_chapter(session, chapter_id, payload, course_id=course_id), message="已保存"
    )


@router.delete("/{course_id}/chapters/{chapter_id}", response_model=ApiResponse[CourseDetail], summary="删除章节及其知识点")
def delete_chapter(course_id: int, chapter_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.delete_chapter(session, chapter_id, course_id=course_id), message="章节已删除")


# ------------------------------------------------------------------ 知识点

@router.get("/{course_id}/knowledge-points", response_model=ApiResponse[list[KnowledgePointSummary]], summary="课程知识点列表")
def list_points(
    course_id: int,
    point_status: str | None = Query(default=None, alias="status", max_length=16),
    q: str | None = Query(default=None, max_length=120),
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.list_points(session, course_id, status=point_status, q=q))


@router.post(
    "/{course_id}/chapters/{chapter_id}/knowledge-points",
    response_model=ApiResponse[CourseDetail],
    summary="新增知识点",
)
def add_point(
    course_id: int,
    chapter_id: int,
    payload: KnowledgePointCreate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(
        course_service.add_point(session, chapter_id, payload, course_id=course_id), message="知识点已添加"
    )


@router.patch(
    "/{course_id}/chapters/{chapter_id}/knowledge-points/reorder",
    response_model=ApiResponse[CourseDetail],
    summary="调整知识点顺序",
)
def reorder_points(
    course_id: int,
    chapter_id: int,
    payload: PointReorderRequest,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(
        course_service.reorder_points(session, chapter_id, payload.ids, course_id=course_id), message="顺序已更新"
    )


@router.patch("/{course_id}/knowledge-points/{point_id}", response_model=ApiResponse[CourseDetail], summary="修改知识点")
def update_point(
    course_id: int,
    point_id: int,
    payload: KnowledgePointUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.update_point(session, point_id, payload, course_id=course_id), message="已保存")


@router.delete("/{course_id}/knowledge-points/{point_id}", response_model=ApiResponse[CourseDetail], summary="删除知识点")
def delete_point(course_id: int, point_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.delete_point(session, point_id, course_id=course_id), message="知识点已删除")


@router.patch(
    "/{course_id}/knowledge-points/{point_id}/status",
    response_model=ApiResponse[CourseDetail],
    summary="更新知识点学习状态",
)
def set_point_status(
    course_id: int,
    point_id: int,
    payload: PointStatusUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(
        course_service.set_point_status(session, point_id, payload.status, course_id=course_id), message="学习状态已更新"
    )


@router.patch("/{course_id}/reorder", response_model=ApiResponse[CourseDetail], summary="批量调整章节/知识点顺序（导入预览）")
def reorder(
    course_id: int,
    payload: ReorderRequest,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.reorder(session, course_id, payload), message="顺序已更新")


# ------------------------------------------------------------------ 扁平路径（P1.1 兼容）

@node_router.get("/knowledge-points/{point_id}", response_model=ApiResponse[KnowledgePointDetail], summary="知识点详情（含正文）")
def get_point(point_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.point_detail(session, point_id))


@node_router.patch("/knowledge-points/{point_id}", response_model=ApiResponse[CourseDetail], summary="修改知识点")
def update_point_flat(
    point_id: int,
    payload: KnowledgePointUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.update_point(session, point_id, payload), message="已保存")


@node_router.delete("/knowledge-points/{point_id}", response_model=ApiResponse[CourseDetail], summary="删除知识点")
def delete_point_flat(point_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.delete_point(session, point_id), message="知识点已删除")


@node_router.patch("/knowledge-points/{point_id}/status", response_model=ApiResponse[CourseDetail], summary="更新知识点学习状态")
def set_point_status_flat(
    point_id: int,
    payload: PointStatusUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.set_point_status(session, point_id, payload.status), message="学习状态已更新")


@node_router.patch("/chapters/{chapter_id}", response_model=ApiResponse[CourseDetail], summary="修改章节")
def update_chapter_flat(
    chapter_id: int,
    payload: ChapterUpdate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.update_chapter(session, chapter_id, payload), message="已保存")


@node_router.delete("/chapters/{chapter_id}", response_model=ApiResponse[CourseDetail], summary="删除章节")
def delete_chapter_flat(chapter_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    return success(course_service.delete_chapter(session, chapter_id), message="章节已删除")


@node_router.post(
    "/chapters/{chapter_id}/knowledge-points",
    response_model=ApiResponse[CourseDetail],
    summary="新增知识点",
)
def add_point_flat(
    chapter_id: int,
    payload: KnowledgePointCreate,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.add_point(session, chapter_id, payload), message="知识点已添加")


@node_router.patch(
    "/chapters/{chapter_id}/knowledge-points/reorder",
    response_model=ApiResponse[CourseDetail],
    summary="调整知识点顺序",
)
def reorder_points_flat(
    chapter_id: int,
    payload: PointReorderRequest,
    session: Session = Depends(db_session),
) -> ApiResponse:
    return success(course_service.reorder_points(session, chapter_id, payload.ids), message="顺序已更新")


@router.get("/{course_id}/pdf-pages", response_model=ApiResponse[dict], summary="预览 PDF 页面教学筛选（不修改课程）")
def review_pdf_pages(course_id: int, session: Session = Depends(db_session)) -> ApiResponse:
    from ...services.pdf_pages import review
    return success(review(course_service.get_course(session, course_id)))


@router.put("/{course_id}/pdf-pages", response_model=ApiResponse[dict], summary="确认可恢复的 PDF 页面教学筛选")
def save_pdf_pages(course_id: int, body: PdfPageSelection, session: Session = Depends(db_session)) -> ApiResponse:
    from ...services.pdf_pages import save_selection
    return success(save_selection(session, course_id, revision=body.revision,
                                  pages=[p.model_dump(by_alias=True) for p in body.pages]))
