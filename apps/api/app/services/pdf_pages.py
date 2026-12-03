"""Reversible PDF teaching projection; never mutates source blocks or learning rows."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy import select, update
from ..core.response import ConflictError, NotFoundError, ValidationError
from ..db.models import Course, LearningSession
from .source_document import source_snapshot

ROLES = {"body", "guide", "cover", "copyright", "contents", "preface", "unknown"}


def suggest_role(text: str) -> dict:
    compact = re.sub(r"[ \t]+", "", text or "")
    lines = [line.strip() for line in compact.splitlines() if line.strip()]
    head = "\n".join(lines[:6])
    # Content evidence takes precedence over front-matter headings, including 引言.
    if re.search(r"(?:定义[：:一二三\d]|例[题\d一二三]|定理[：:一二三\d]|证明[：:]|def\s+\w+\()", text):
        role, reason = "body", "检测到定义、例题或推导内容；保守保留"
    elif re.search(r"图书在版编目|CIP|版权所有|版权页", compact, re.I) and re.search(r"ISBN|版权|出版|印刷", compact, re.I):
        role, reason = "copyright", "检测到出版编目/版权信息"
    elif any(line in {"目录", "目次", "CONTENTS", "TableofContents"} for line in lines[:5]):
        role, reason = "contents", "检测到独立目录标题；作为导航参考"
    elif any(line in {"前言", "序言", "序", "Preface", "PREFACE"} for line in lines[:5]):
        role, reason = "preface", "前言建议作为可选阅读，请核对混合内容"
    elif re.search(r"学习目标|教学目标|知识结构|本讲目标|本章目标", head):
        role, reason = "guide", "检测到学习目标或知识结构；保留学习导读"
    elif any(line in {"封面", "扉页"} for line in lines[:3]):
        role, reason = "cover", "检测到封面/扉页标记"
    elif len(compact) < 400 and re.search(r"出版社|PRESS", compact, re.I) and re.search(r"考研|基础\d*讲|基础30讲|高等数学|高数|张宇", compact) and not re.search(r"[。；=∫∑]|第.{1,5}[章节]", compact):
        role, reason = "cover", "短标题、作者/出版社组合，疑似封面；可手动恢复"
    else:
        role, reason = "unknown", "无法可靠判断，默认保留；请对照原页确认"
    return {"role": role, "included": role not in {"cover", "copyright", "contents", "preface"}, "reason": reason}


def page_blocks(source: dict) -> dict[int, list[dict]]:
    result: dict[int, list[dict]] = {}
    for block in source.get("blocks", []):
        number = block.get("source_location", {}).get("page_number")
        if isinstance(number, int) and number > 0:
            result.setdefault(number, []).append(block)
    return result


def review(course: Course) -> dict:
    source = source_snapshot(course)
    if not source or source.get("source_type") != "pdf":
        return {"available": False, "revision": 0, "pages": []}
    policy = source.get("page_selection", {})
    pages = []
    mapping = source.get("point_sources", {})
    for number, blocks in sorted(page_blocks(source).items()):
        text = "\n".join(b.get("content", {}).get("text", "") for b in blocks)
        suggested = suggest_role(text)
        current = policy.get("pages", {}).get(str(number), {})
        ids = {b["id"] for b in blocks}
        pages.append({"pageNumber": number, "role": current.get("role", "unknown"),
                      "included": current.get("included", True), "suggestedRole": suggested["role"],
                      "suggestedIncluded": suggested["included"], "reason": suggested["reason"],
                      "excerpt": text[:220], "pointIds": [int(pid) for pid, refs in mapping.items() if ids.intersection(refs)]})
    return {"available": True, "revision": policy.get("revision", 0), "pages": pages}


def initialize_selection(course: Course) -> None:
    preview = review(course)
    if not preview["available"]:
        return
    meta = json.loads(course.parse_meta)
    meta["source_document"]["page_selection"] = {"revision": 1, "pages": {
        str(p["pageNumber"]): {"role": p["suggestedRole"], "included": p["suggestedIncluded"]} for p in preview["pages"]}}
    course.parse_meta = json.dumps(meta, ensure_ascii=False)


def excluded_pages(course: Course) -> set[int]:
    source = source_snapshot(course) or {}
    return {int(number) for number, entry in source.get("page_selection", {}).get("pages", {}).items() if entry.get("included") is False}


def point_blocks(course: Course, point, *, included_only: bool = False) -> list[dict]:
    source = source_snapshot(course) or {}
    ids = set(source.get("point_sources", {}).get(str(getattr(point, "id", None)), []))
    excluded = excluded_pages(course) if included_only else set()
    return [b for b in source.get("blocks", []) if b["id"] in ids and b.get("source_location", {}).get("page_number") not in excluded]


def point_enabled(course: Course, point) -> bool:
    if getattr(course, "source_type", "") != "pdf":
        return True
    blocks = point_blocks(course, point)
    return not blocks or bool(point_blocks(course, point, included_only=True))


def is_teaching_point(point) -> bool:
    chapter = getattr(point, "chapter", None)
    course = getattr(chapter, "course", None)
    return course is None or point_enabled(course, point)


def require_teaching_point(course: Course, point) -> None:
    if not point_enabled(course, point):
        raise ConflictError("此页已设为非教学阅读，不参与提问或掌握度统计。请在课程详情的 PDF 页面筛选中恢复后再学习。")


def lock_metadata(session, course: Course) -> None:
    # A database write lock serializes metadata read-modify-write across requests.
    session.execute(update(Course).where(Course.id == course.id).values(parse_meta=Course.parse_meta, updated_at=Course.updated_at))
    session.refresh(course, attribute_names=["parse_meta"])


def save_selection(session, course_id: int, *, revision: int, pages: list[dict]) -> dict:
    course = session.get(Course, course_id)
    if course is None:
        raise NotFoundError("课程不存在")
    lock_metadata(session, course)
    preview = review(course)
    if not preview["available"]:
        raise ValidationError("该课程没有可筛选的 PDF 来源快照")
    if revision != preview["revision"]:
        raise ConflictError("页面筛选已变更，请刷新预览后重试")
    expected = {p["pageNumber"] for p in preview["pages"]}
    if len(pages) != len(expected) or {p.get("pageNumber") for p in pages} != expected:
        raise ValidationError("请提交完整且不重复的原 PDF 页码；不能删除来源页")
    if any(p.get("role") not in ROLES or type(p.get("included")) is not bool for p in pages):
        raise ValidationError("页面类型或教学开关无效")
    from . import stream_registry
    if any(stream_registry.is_active(sid) for sid in session.scalars(select(LearningSession.id).where(LearningSession.course_id == course_id))):
        raise ConflictError("课程正在生成教学回答，请先停止生成再调整页面")
    meta = json.loads(course.parse_meta)
    meta["source_document"]["page_selection"] = {"revision": revision + 1, "pages": {
        str(p["pageNumber"]): {"role": p["role"], "included": p["included"]} for p in pages}}
    course.parse_meta = json.dumps(meta, ensure_ascii=False)
    course.updated_at = datetime.now(timezone.utc)
    session.commit()
    return review(course)
