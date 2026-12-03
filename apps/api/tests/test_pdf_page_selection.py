"""Reversible PDF participation: source and learning records are never removed."""
import json
import pytest
from app.services import pdf_pages, course_service, classroom_service, learning
from app.core.response import ConflictError, ValidationError


@pytest.mark.parametrize("text,role,included", [
    ("封面\n高等数学基础30讲", "cover", False),
    ("图书在版编目 CIP\nISBN 978-7-1234-5678-9\n版权所有", "copyright", False),
    ("目录\n第一章 函数 …… 1\n第二章 极限 …… 20", "contents", False),
    ("前言\n本书为读者介绍学习方法，感谢各位读者。", "preface", False),
    ("引言\n定义：设函数 f(x) 在区间内有意义。例1 求极限。", "body", True),
    ("第1讲 函数极限与连续\n学习目标\n基础知识结构", "guide", True),
    ("知识结构图", "guide", True),
    ("", "unknown", True),
    ("这篇文章讨论目录设计与版权保护的技术。", "unknown", True),
])
def test_conservative_suggestions(text, role, included):
    suggestion = pdf_pages.suggest_role(text)
    assert suggestion["role"] == role
    assert suggestion["included"] is included


def source_for(point_id):
    return {"schema_version": 1, "document_id": "fixture", "source_name": "fixture.pdf", "source_type": "pdf", "warnings": [],
            "blocks": [{"id": "p1", "content_type": "paragraph", "content": {"text": "封面\n数学教材", "runs": []}, "material_refs": [], "source_location": {"page_number": 1}},
                       {"id": "p2", "content_type": "paragraph", "content": {"text": "定义：函数及例题", "runs": []}, "material_refs": [], "source_location": {"page_number": 2}}],
            "point_sources": {str(point_id): ["p1"]}}


def prepare(db, seeded):
    course, chapter, point, row = (seeded[k] for k in ("course", "chapter", "point", "session"))
    course.source_type = "pdf"
    course.parse_meta = json.dumps({"source_document": source_for(point.id)})
    db.commit()
    return course, point, row


def test_preview_of_existing_course_never_changes_records_and_save_is_reversible(db, seeded):
    course, point, row = prepare(db, seeded)
    original = course.parse_meta
    preview = pdf_pages.review(course)
    assert preview["revision"] == 0
    assert preview["pages"][0]["included"] is True
    assert preview["pages"][0]["suggestedIncluded"] is False
    assert course.parse_meta == original
    selection = [{"pageNumber": 1, "role": "cover", "included": False}, {"pageNumber": 2, "role": "body", "included": True}]
    pdf_pages.save_selection(db, course.id, revision=0, pages=selection)
    assert not pdf_pages.point_enabled(course, point)
    assert course_service.to_summary(course).knowledge_point_count == 0
    assert learning.status_counts([point])["total"] == 0
    with pytest.raises(ConflictError):
        classroom_service.load_entities(db, course.id, point.id)
    assert row.knowledge_point_id == point.id
    assert json.loads(course.parse_meta)["source_document"]["blocks"] == json.loads(original)["source_document"]["blocks"]
    with pytest.raises(ConflictError):
        pdf_pages.save_selection(db, course.id, revision=0, pages=selection)
    db.rollback()
    selection[0]["included"] = True
    pdf_pages.save_selection(db, course.id, revision=1, pages=selection)
    assert classroom_service.load_entities(db, course.id, point.id)[2].id == point.id
    assert course_service.to_summary(course).knowledge_point_count == 1


def test_import_initialization_and_invalid_pages(db, seeded):
    course, point, _ = prepare(db, seeded)
    pdf_pages.initialize_selection(course)
    db.commit()
    assert not pdf_pages.point_enabled(course, point)
    assert len(course.chapters[0].knowledge_points) == 1
    with pytest.raises(ValidationError):
        pdf_pages.save_selection(db, course.id, revision=1, pages=[{"pageNumber": 99, "role": "body", "included": True}])


def test_mixed_point_teaching_does_not_include_excluded_page(db, seeded):
    from app.services.teaching_prompt import build_context_block
    course, point, _ = prepare(db, seeded)
    source = source_for(point.id)
    source["point_sources"][str(point.id)] = ["p1", "p2"]
    course.parse_meta = json.dumps({"source_document": source})
    point.content = "封面数学教材\n定义：函数及例题"
    pdf_pages.initialize_selection(course)
    assert pdf_pages.point_enabled(course, point)
    text = build_context_block(course, point.chapter, point)
    assert "定义：函数及例题" in text
    assert "封面数学教材" not in text


def test_excluded_history_remains_readable_but_new_teaching_is_blocked(client, db, seeded):
    from app.db.models import ChatMessage
    course, point, row = prepare(db, seeded)
    message = ChatMessage(session_id=row.id, role="assistant", content="保留的历史讲解")
    db.add(message)
    db.commit()
    pdf_pages.initialize_selection(course)
    db.commit()
    for path in (f"/api/v1/classroom/sessions/{row.id}", f"/api/v1/classroom/sessions/{row.id}/messages"):
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert "保留的历史讲解" in response.text
    with pytest.raises(ConflictError):
        classroom_service.open_session(db, course_id=course.id, point_id=point.id)


def test_report_chapter_counts_exclude_non_teaching_pages(db, seeded):
    from app.services import archive
    course, point, _ = prepare(db, seeded)
    point.learning_status = "completed"
    pdf_pages.initialize_selection(course)
    db.commit()
    result = archive.report(db, course_id=course.id)
    chapter = result["courseReport"]["chapters"][0]
    assert chapter["knowledgePointCount"] == 0
    assert chapter["completedPoints"] == 0


def test_mixed_point_does_not_leak_excluded_diagrams(db, seeded, monkeypatch):
    from app.services import teaching_prompt
    course, point, _ = prepare(db, seeded)
    source = source_for(point.id)
    source["point_sources"][str(point.id)] = ["p1", "p2"]
    course.parse_meta = json.dumps({"source_document": source})
    pdf_pages.initialize_selection(course)
    monkeypatch.setattr(teaching_prompt, "get_teaching_material", lambda *a, **kw: {
        "available": True, "nodes": [], "diagrams": [
            {"title": "EXCLUDED_DIAGRAM", "source_location": {"page_number": 1}, "nodes": [], "edges": []},
            {"title": "INCLUDED_DIAGRAM", "source_location": {"page_number": 2}, "nodes": [], "edges": []},
        ]})
    text = teaching_prompt.build_context_block(course, point.chapter, point)
    assert "INCLUDED_DIAGRAM" in text
    assert "EXCLUDED_DIAGRAM" not in text


def test_page_selection_api_and_source_filters(client, db, seeded):
    course, point, _ = prepare(db, seeded)
    base = f"/api/v1/courses/{course.id}"
    original = course.parse_meta
    preview = client.get(base + "/pdf-pages").json()["data"]
    assert preview["revision"] == 0
    assert preview["pages"][0]["included"]
    db.refresh(course)
    assert course.parse_meta == original
    pages = [{"pageNumber": p["pageNumber"], "role": p["suggestedRole"], "included": p["suggestedIncluded"]} for p in preview["pages"]]
    assert client.put(base + "/pdf-pages", json={"revision": 0, "pages": [pages[0], pages[0]]}).status_code == 422
    response = client.put(base + "/pdf-pages", json={"revision": 0, "pages": pages})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["revision"] == 1
    assert client.put(base + "/pdf-pages", json={"revision": 0, "pages": pages}).status_code == 409
    all_pages = client.get(base + "/source-document").json()["data"]
    teaching = client.get(base + "/source-document", params={"teachingOnly": True}).json()["data"]
    exact = client.get(base + "/source-document", params={"pageNumber": 1}).json()["data"]
    assert all_pages["total"] == 2 and teaching["total"] == 1
    assert teaching["blocks"][0]["source_location"]["page_number"] == 2
    assert exact["total"] == 1 and exact["blocks"][0]["source_location"]["page_number"] == 1


def test_selection_blocked_while_teaching_stream_active(db, seeded, monkeypatch):
    from app.services import stream_registry
    course, point, _ = prepare(db, seeded)
    monkeypatch.setattr(stream_registry, "is_active", lambda sid: True)
    with pytest.raises(ConflictError):
        pdf_pages.save_selection(db, course.id, revision=0, pages=[
            {"pageNumber": 1, "role": "cover", "included": False},
            {"pageNumber": 2, "role": "body", "included": True},
        ])
    assert pdf_pages.review(course)["revision"] == 0


def test_other_account_cannot_preview_save_or_analyze_pdf(client, db, seeded):
    import os
    from app.db.models import User
    from app.services.auth import hash_password
    course, point, _ = prepare(db, seeded)
    email = f"pdf-outsider-{os.urandom(4).hex()}@example.test"
    outsider = User(email=email, password_hash=hash_password("pdf-test-only-password"), role="user")
    db.add(outsider); db.commit()
    response = client.post("/api/v1/auth/login", json={"email": email, "password": "pdf-test-only-password"})
    assert response.status_code == 200
    headers = {"X-CSRF-Token": response.json()["data"]["csrfToken"]}
    base = f"/api/v1/courses/{course.id}"
    assert client.get(base + "/pdf-pages").status_code == 404
    assert client.put(base + "/pdf-pages", headers=headers, json={"revision": 0, "pages": []}).status_code == 404
    assert client.get(base + "/source-document", params={"pageNumber": 1}).status_code == 404
    vision = base + f"/knowledge-points/{point.id}/source-vision"
    assert client.get(vision).status_code == 404
    assert client.post(vision, headers=headers, json={"materialId": 1, "modelConfigId": 1}).status_code == 404


def test_weekly_point_metrics_exclude_hidden_pages_but_keep_activity_history(db, seeded):
    from app.db.models import LearningActivity, MasteryHistory
    from app.services import archive, mastery, breakpoints
    course, point, row = prepare(db, seeded)
    before = archive.overview(db)["week"]
    activity = LearningActivity(course_id=course.id, knowledge_point_id=point.id, session_id=row.id, active_seconds=30)
    history = MasteryHistory(course_id=course.id, knowledge_point_id=point.id, session_id=row.id,
        from_state=mastery.NOT_STARTED, to_state=mastery.INDEPENDENT, reason="历史证据保留")
    db.add_all([activity, history])
    pdf_pages.initialize_selection(course)
    db.commit()
    weekly = archive.overview(db)["week"]
    assert weekly["completedPoints"] == before["completedPoints"]
    assert weekly["studiedPoints"] == before["studiedPoints"]
    report = archive.report(db, course_id=course.id)
    assert report["weekCompletedPoints"] == 0 and report["weekStudiedPoints"] == 0
    assert report["weekSeconds"] == 30
    assert report["recentProgress"][0]["pointTitle"] == point.title
    assert db.get(MasteryHistory, history.id) is not None
    resume = breakpoints.resume_info(db)
    assert resume is None or resume.get("pointId") != point.id



@pytest.mark.parametrize("view_name", ["overview", "course_progress"])
def test_archive_mixed_database_and_in_memory_times_are_normalized(db, seeded, monkeypatch, view_name):
    from datetime import datetime, timedelta, timezone
    from app.db.models import LearningActivity
    from app.services import archive

    course, point, row = prepare(db, seeded)
    course.last_studied_at = datetime.now(timezone.utc) + timedelta(days=1)
    activity = LearningActivity(course_id=course.id, knowledge_point_id=point.id, session_id=row.id)
    db.add(activity)
    db.commit()
    # SQLite reloads naive UTC, while expire_on_commit=False retains aware values.
    db.refresh(activity)
    assert activity.last_heartbeat_at.tzinfo is None
    assert course.last_studied_at.tzinfo is not None
    monkeypatch.setattr(archive, "_active_courses", lambda session: [course])

    result = getattr(archive, view_name)(db)
    timestamp = result["lastStudiedAt"] if view_name == "overview" else result[0]["lastStudiedAt"]
    assert timestamp.tzinfo == timezone.utc
