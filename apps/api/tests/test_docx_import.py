"""P2.1 integration: real DOCX -> atomic import -> sources -> unified teaching.

Run only with explicit temporary MASTERY_LAB_DATA_DIR / DATABASE_URL (the
suite conftest also supplies isolated defaults). No model/credential access.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import struct
import threading
import zlib
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, settings
from app.db import SessionLocal
from app.db.models import AppSetting, Chapter, Course, KnowledgePoint, LearningSession, Material
from app.services import course_service, material_library, prompt_assembler, teaching_prompt
from app.services.source_document import walk_blocks

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lK3Q6wAAAABJRU5ErkJggg=="
)
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture(autouse=True)
def isolated_storage_only():
    assert os.environ.get("MASTERY_LAB_DATA_DIR")
    assert os.environ.get("MASTERY_LAB_DATABASE_URL")
    assert settings.data_dir.resolve() == Path(os.environ["MASTERY_LAB_DATA_DIR"]).resolve()
    assert settings.data_dir.resolve() != (REPO_ROOT / "data").resolve()
    assert settings.resolved_database_url == os.environ["MASTERY_LAB_DATABASE_URL"]
    assert str((REPO_ROOT / "data").resolve()).replace("\\", "/") not in settings.resolved_database_url


@pytest.fixture
def docx_bytes():
    doc = Document()
    doc.add_heading("集成教材：Python 基础", 0)
    doc.add_paragraph("开篇正文必须进入知识点。")
    doc.add_heading("第一章 变量", 1)
    doc.add_paragraph("章节介绍不能丢失。")
    doc.add_heading("变量赋值", 2)
    doc.add_paragraph("原始变量正文：变量保存对象引用。")
    doc.add_paragraph("user_name = [n * 2 for n in values]; ${value}")
    paragraph = doc.add_paragraph("图前")
    paragraph.add_run().add_picture(io.BytesIO(PNG))
    paragraph.add_run("图后")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "表格中的类型"
    nested = table.cell(0, 1).add_table(rows=1, cols=1)
    nested.cell(0, 0).text = "嵌套表内容"
    nested.cell(0, 0).paragraphs[0].add_run().add_picture(io.BytesIO(PNG))
    doc.add_heading("变量命名", 2)
    doc.add_paragraph("名称应表达意图。")
    doc.add_heading("第二章 条件", 1)
    doc.add_heading("条件分支", 2)
    doc.add_paragraph("最终段落：if 判断条件。")
    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()


def upload(client, data, name="集成教材.docx"):
    return client.post("/api/v1/courses/upload", files={"file": (name, data, MIME)})


def imported(client, data):
    response = upload(client, data)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def points(course):
    return [point for chapter in course["chapters"] for point in chapter["knowledgePoints"]]


def source(client, course_id, **params):
    response = client.get(f"/api/v1/courses/{course_id}/source-document", params=params)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def snapshot():
    with SessionLocal() as db:
        counts = tuple(db.scalar(select(func.count()).select_from(model))
                       for model in (Course, Chapter, KnowledgePoint, Material))
    files = {}
    for root in (settings.courses_dir, settings.materials_dir):
        if root.exists():
            for path in root.rglob("*"):
                if path.is_file():
                    files[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    return counts, files


def test_upload_confirm_source_and_nested_images(client, docx_bytes):
    course = imported(client, docx_bytes)
    cid = course["id"]
    assert course["status"] == "draft"
    assert course["sourceType"] == "docx"
    assert course["title"] == "集成教材：Python 基础"
    assert "sourceDocument" not in course and "source_document" not in course
    preview = source(client, cid)
    assert preview["available"] is True
    assert UUID(preview["documentId"])
    assert preview["sourceName"] == "集成教材.docx"
    assert preview["sourceType"] == "docx"
    assert preview["total"] == len(preview["blocks"])
    assert preview["offset"] == 0 and preview["limit"] == 100
    assert "document_id" not in preview
    assert all("source_location" in block and "sourceLocation" not in block for block in preview["blocks"])
    media = client.get(f"/api/v1/courses/{cid}/materials").json()["data"]
    assert len(media) == 1  # One asset, two occurrences including a nested table.
    mid = media[0]["id"]
    assert client.get(media[0]["url"]).content == PNG
    image_blocks = [block for block in walk_blocks(preview["blocks"])
                    if any(run.get("image_key") for run in block["content"].get("runs", []))]
    assert len(image_blocks) == 2
    for block in image_blocks:
        assert block["material_refs"] == [mid]
        for run in block["content"]["runs"]:
            if run.get("image_key"):
                assert run["material_id"] == mid
    tables = [block for block in walk_blocks(preview["blocks"]) if block["content_type"] == "table"]
    assert len(tables) == 2 and all(block["material_refs"] == [mid] for block in tables)
    contents = [client.get(f"/api/v1/knowledge-points/{point['id']}").json()["data"]["content"]
                for point in points(course)]
    text = "\n".join(contents)
    for expected in ("开篇正文", "章节介绍不能丢失", "原始变量正文", "嵌套表内容", "最终段落", f"material://{mid}"):
        assert expected in text
    assert "[图片引用 " not in text
    with SessionLocal() as db:
        row = db.get(Course, cid)
        original = settings.data_dir / row.source_file
        assert original.read_bytes() == docx_bytes
        meta = json.loads(row.parse_meta)["source_document"]
        assert meta["schema_version"] == 1 and meta["parser_version"] == "docx-v1"
        assert meta["source_sha256"] == hashlib.sha256(docx_bytes).hexdigest()
        assert set(meta["point_sources"]) == {str(point["id"]) for point in points(course)}
        all_ids = {block["id"] for block in preview["blocks"]}
        assert {bid for ids in meta["point_sources"].values() for bid in ids} == all_ids
        ref = json.loads(db.get(Material, mid).source_ref)
        assert ref["document_id"] == meta["document_id"]
        assert len(ref["locations"]) == 2
    confirmed = client.post(f"/api/v1/courses/{cid}/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["data"]["status"] == "active"
    assert source(client, cid) == preview
    assert str(settings.data_dir) not in json.dumps(preview, ensure_ascii=False)


def test_source_pagination_ownership_legacy_and_manual_points(client, seeded, docx_bytes):
    course = imported(client, docx_bytes)
    cid = course["id"]
    full = source(client, cid)
    page = source(client, cid, offset=1, limit=2)
    assert page["blocks"] == full["blocks"][1:3] and page["total"] == full["total"]
    assert source(client, cid, offset=99999)["blocks"] == []
    for params in ({"offset": -1}, {"limit": 0}, {"limit": 201}, {"pointId": 0}):
        assert client.get(f"/api/v1/courses/{cid}/source-document", params=params).status_code == 422
    assert source(client, cid, limit=200)["limit"] == 200
    pid = next(p["id"] for p in points(course) if p["title"] == "变量赋值")
    with SessionLocal() as db:
        ids = json.loads(db.get(Course, cid).parse_meta)["source_document"]["point_sources"][str(pid)]
    selected = source(client, cid, pointId=pid)
    assert [block["id"] for block in selected["blocks"]] == ids
    assert selected["total"] == len(ids)
    legacy_id, foreign_point = seeded["course"].id, seeded["point"].id
    for course_id, point_id in ((cid, foreign_point), (legacy_id, pid), (cid, 99999999)):
        assert client.get(f"/api/v1/courses/{course_id}/source-document", params={"pointId": point_id}).status_code == 404
    assert client.get("/api/v1/courses/99999999/source-document").status_code == 404
    legacy = source(client, legacy_id)
    assert legacy["available"] is False and legacy["total"] == 0 and legacy["blocks"] == []
    response = client.post(f"/api/v1/courses/{cid}/chapters/{course['chapters'][0]['id']}/knowledge-points",
                           json={"title": "手工知识点", "content": "手工正文"})
    assert response.status_code in (200, 201)
    added = next(p for p in points(response.json()["data"]) if p["title"] == "手工知识点")
    assert source(client, cid, pointId=added["id"])["blocks"] == []
    with SessionLocal() as db:
        assert str(added["id"]) not in json.loads(db.get(Course, cid).parse_meta)["source_document"]["point_sources"]


def test_mapping_survives_edits_and_reorders_and_is_removed_on_deletion(client, docx_bytes):
    course = imported(client, docx_bytes)
    cid = course["id"]
    original = source(client, cid)
    chapter = next(ch for ch in course["chapters"] if ch["title"] == "第一章 变量")
    point = next(p for p in chapter["knowledgePoints"] if p["title"] == "变量赋值")
    selected = source(client, cid, pointId=point["id"])
    requests = [
        (f"/api/v1/courses/{cid}", {"title": "改名课程"}),
        (f"/api/v1/courses/{cid}/chapters/{chapter['id']}", {"title": "改名章节"}),
        (f"/api/v1/courses/{cid}/knowledge-points/{point['id']}", {"title": "改名知识点", "content": "编辑后的正文"}),
        (f"/api/v1/courses/{cid}/chapters/reorder", {"ids": [ch["id"] for ch in reversed(course["chapters"])]}),
        (f"/api/v1/courses/{cid}/chapters/{chapter['id']}/knowledge-points/reorder",
         {"ids": [p["id"] for p in reversed(chapter["knowledgePoints"])]}),
    ]
    for path, payload in requests:
        response = client.patch(path, json=payload)
        assert response.status_code == 200, response.text
    assert source(client, cid) == original
    assert source(client, cid, pointId=point["id"]) == selected
    assert client.delete(f"/api/v1/knowledge-points/{point['id']}").status_code == 200
    with SessionLocal() as db:
        assert str(point["id"]) not in json.loads(db.get(Course, cid).parse_meta)["source_document"]["point_sources"]
    assert client.get(f"/api/v1/courses/{cid}/source-document", params={"pointId": point["id"]}).status_code == 404
    assert client.delete(f"/api/v1/courses/{cid}/chapters/{chapter['id']}").status_code == 200
    with SessionLocal() as db:
        mapping = json.loads(db.get(Course, cid).parse_meta)["source_document"]["point_sources"]
        assert all(str(p["id"]) not in mapping for p in chapter["knowledgePoints"])
    assert source(client, cid) == original  # Immutable source blocks, only mappings removed.


def test_unified_teaching_uses_actual_docx_and_current_edited_text(client, docx_bytes):
    from app.schemas.teaching import TeachingAction
    from app.services.teaching_state import TeachingStateMachine

    course = imported(client, docx_bytes)
    cid = course["id"]
    pid = next(p["id"] for p in points(course) if p["title"] == "变量赋值")
    with SessionLocal() as db:
        row, point = db.get(Course, cid), db.get(KnowledgePoint, pid)
        original_context = teaching_prompt.build_context_block(row, point.chapter, point)
        assert "原始变量正文" in original_context and "嵌套表内容" in original_context
        assert "user_name = [n * 2 for n in values]; ${value}" in original_context
        assert "[教材来源]" in original_context and "word/document.xml" in original_context
        assert "未进行图像识别" in original_context
    assert client.post(f"/api/v1/courses/{cid}/confirm").status_code == 200
    edited = "用户修订：变量绑定对象，教学以本次修订为准。"
    assert client.patch(f"/api/v1/courses/{cid}/knowledge-points/{pid}", json={"content": edited}).status_code == 200
    with SessionLocal() as db:
        row, point = db.get(Course, cid), db.get(KnowledgePoint, pid)
        messages = prompt_assembler.free_chat_messages(row, point.chapter, point, [])
        context = next(m["content"] for m in messages if "[课程上下文]" in m["content"])
        assert edited in context and "[教材来源]" in context
        assert context.index(edited) < context.index("[教材来源]")
        assert "当前" in context and "正文为准" in context
        session_row = LearningSession(course_id=cid, knowledge_point_id=pid)
        db.add(session_row)
        db.commit()
        machine = TeachingStateMachine(db)
        view = machine.view(machine.ensure(session_row.id))
        operation = machine.begin(session_row.id, TeachingAction(request_id=uuid4(), expected_revision=view["revision"], action="START"), "isolated-no-network")
        progress = machine.ensure(session_row.id)
        messages = prompt_assembler.teaching_messages(db, session_row, progress, operation, "")
        context = next(m["content"] for m in messages if "[课程上下文]" in m["content"])
        assert edited in context and "集成教材.docx" in context and "[教材来源]" in context


def test_docx_course_deletion_and_cross_course_media(client, seeded, docx_bytes):
    course = imported(client, docx_bytes)
    cid = course["id"]
    asset = client.get(f"/api/v1/courses/{cid}/materials").json()["data"][0]
    with SessionLocal() as db:
        original = settings.data_dir / db.get(Course, cid).source_file
        media = settings.data_dir / db.get(Material, asset["id"]).relative_path
    assert client.get(f"/api/v1/courses/{seeded['course'].id}/materials/{asset['id']}/content").status_code == 404
    assert client.delete(f"/api/v1/courses/{cid}").status_code == 200
    assert not original.exists() and not media.exists()
    assert client.get(asset["url"]).status_code == 404
    with SessionLocal() as db:
        assert db.get(Course, cid) is None and db.get(Material, asset["id"]) is None


@pytest.mark.parametrize("kind", ["empty", "notzip", "truncated", "deflate", "emptydoc", "missing", "badxml", "dtd", "traversal", "macro"])
def test_malformed_docx_is_safe_and_leaves_nothing(client, docx_bytes, kind):
    if kind == "empty":
        data = b""
    elif kind == "notzip":
        data = b"not an office document"
    elif kind == "truncated":
        data = b"PK\x03\x04broken"
    elif kind == "deflate":
        raw = bytearray(docx_bytes)
        with ZipFile(io.BytesIO(raw)) as archive:
            entry = archive.getinfo("word/document.xml")
        assert entry.compress_type == ZIP_DEFLATED
        name_size, extra_size = struct.unpack_from("<HH", raw, entry.header_offset + 26)
        start = entry.header_offset + 30 + name_size + extra_size
        # Reserved DEFLATE BTYPE=3: preserve the ZIP headers and directory so
        # this exercises decompression handling rather than a generic ZIP error.
        raw[start] = (raw[start] & ~0b110) | 0b110
        data = bytes(raw)
        with ZipFile(io.BytesIO(data)) as archive:
            with pytest.raises(zlib.error):
                archive.read("word/document.xml")
    elif kind == "emptydoc":
        buffer = io.BytesIO()
        Document().save(buffer)
        data = buffer.getvalue()
    else:
        with ZipFile(io.BytesIO(docx_bytes)) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        if kind == "missing": entries.pop("word/document.xml")
        if kind == "badxml": entries["word/document.xml"] = b"<private-path>C:/secret</broken>"
        if kind == "dtd": entries["word/document.xml"] = b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///secret">]><x>&a;</x>'
        if kind == "traversal": entries["../escape.xml"] = b"<x/>"
        if kind == "macro": entries["word/vbaProject.bin"] = b"macro"
        buffer = io.BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            for name, value in entries.items(): archive.writestr(name, value)
        data = buffer.getvalue()
    before = snapshot()
    folders = set(settings.courses_dir.iterdir())
    response = upload(client, data, "损坏.docx")
    if kind == "deflate":
        assert response.status_code == 422, response.text
        assert "zlib" not in response.text and "invalid block type" not in response.text
    else:
        assert response.status_code in (400, 422), response.text
    assert response.json()["code"] != 0
    assert str(settings.data_dir) not in response.text and "C:/secret" not in response.text
    assert snapshot() == before and set(settings.courses_dir.iterdir()) == folders


@pytest.mark.parametrize("name", ["legacy.doc", "macro.docm"])
def test_only_docx_extension_is_added(client, docx_bytes, name):
    before = snapshot()
    assert upload(client, docx_bytes, name).status_code == 415
    assert snapshot() == before


def test_upload_size_failure_removes_original_folder(client, docx_bytes, monkeypatch):
    monkeypatch.setattr(settings, "max_material_bytes", 32)
    before, folders = snapshot(), set(settings.courses_dir.iterdir())
    assert upload(client, docx_bytes).status_code == 413
    assert snapshot() == before and set(settings.courses_dir.iterdir()) == folders


def test_import_single_commit_and_sequential_worker(client, docx_bytes, monkeypatch):
    from app.api.v1 import courses as routes

    calls, threads = [], {}
    real_save, real_parse, real_create, real_commit = routes.save_material, routes.parse_material, course_service.create_draft, Session.commit

    async def save(*args, **kwargs):
        threads["event_loop"] = threading.get_ident()
        return await real_save(*args, **kwargs)

    def parse(*args, **kwargs):
        threads["parse"] = threading.get_ident()
        return real_parse(*args, **kwargs)

    def create(*args, **kwargs):
        threads["persist"] = threading.get_ident()
        return real_create(*args, **kwargs)

    def commit(db):
        calls.append(threading.get_ident())
        return real_commit(db)

    monkeypatch.setattr(routes, "save_material", save)
    monkeypatch.setattr(routes, "parse_material", parse)
    monkeypatch.setattr(course_service, "create_draft", create)
    monkeypatch.setattr(Session, "commit", commit)
    imported(client, docx_bytes)
    assert len(calls) == 1
    assert threads["parse"] == threads["persist"] == calls[0]
    assert threads["event_loop"] != threads["parse"]


@pytest.mark.parametrize("failure", ["commit", "projection", "disk", "partial_disk", "source_disk", "bad_asset", "parse", "response"])
def test_import_failure_rolls_back_only_owned_files(client, seeded, docx_bytes, monkeypatch, failure):
    from app.api.v1 import courses as routes
    from app.services import source_document

    foreign = client.post(f"/api/v1/courses/{seeded['course'].id}/materials", files={"file": ("keep.png", PNG, "image/png")})
    assert foreign.status_code == 201
    before, folders = snapshot(), set(settings.courses_dir.iterdir())
    with SessionLocal() as db:
        high_water = db.get(AppSetting, "material_id_high_water").value
    real_parse, real_open, real_project = routes.parse_material, Path.open, source_document.project_document
    reached = []

    def fail(*args, **kwargs):
        reached.append(failure)
        raise RuntimeError("private C:/secret/key must not leak")

    if failure == "commit": monkeypatch.setattr(Session, "commit", fail)
    if failure == "response": monkeypatch.setattr(course_service, "to_detail", fail)
    if failure == "projection":
        def fail_after_images(document, *args, **kwargs):
            if any(run.get("material_id") for block in walk_blocks(document["blocks"]) for run in block["content"].get("runs", [])):
                fail()
            return real_project(document, *args, **kwargs)
        monkeypatch.setattr(source_document, "project_document", fail_after_images)
    if failure == "parse": monkeypatch.setattr(routes, "parse_material", fail)
    if failure == "bad_asset":
        def corrupted(saved):
            parsed = real_parse(saved)
            parsed.assets.append({**parsed.assets[0], "key": "second-bad-asset", "data": b"fake image"})
            reached.append(failure)
            return parsed
        monkeypatch.setattr(routes, "parse_material", corrupted)
    if failure in ("disk", "partial_disk", "source_disk"):
        class PartialWrite:
            def __init__(self, path, mode, *args, **kwargs):
                self.handle = real_open(path, mode, *args, **kwargs)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()

            def write(self, data):
                self.handle.write(data[:8])
                reached.append(failure)
                raise OSError("private C:/secret/partial write")

        def broken_open(path, mode="r", *args, **kwargs):
            root = settings.courses_dir if failure == "source_disk" else settings.materials_dir
            # Windows settings may retain an 8.3 TEMP alias while storage paths
            # are already resolved to long names. Compare canonical paths only.
            if mode == "xb" and root.resolve() in path.resolve().parents:
                if failure == "disk":
                    reached.append(failure)
                    raise OSError("private C:/secret/disk failure")
                return PartialWrite(path, mode, *args, **kwargs)
            return real_open(path, mode, *args, **kwargs)
        monkeypatch.setattr(Path, "open", broken_open)
    response = upload(client, docx_bytes)
    assert reached == [failure]
    assert 400 <= response.status_code < 600 and response.status_code != 415, response.text
    assert response.json()["code"] != 0
    assert "C:/secret" not in response.text and str(settings.data_dir) not in response.text
    assert snapshot() == before
    assert set(settings.courses_dir.iterdir()) == folders
    with SessionLocal() as db:
        assert db.get(AppSetting, "material_id_high_water").value == high_water
    assert client.get(foreign.json()["data"]["url"]).content == PNG

def test_import_respects_historical_material_high_water(client, seeded, docx_bytes):
    first = client.post(f"/api/v1/courses/{seeded['course'].id}/materials", files={"file": ("old.png", PNG, "image/png")}).json()["data"]
    assert client.delete(f"/api/v1/courses/{seeded['course'].id}/materials/{first['id']}").status_code == 200
    course = imported(client, docx_bytes)
    media = client.get(f"/api/v1/courses/{course['id']}/materials").json()["data"]
    assert media[0]["id"] > first["id"]

@pytest.mark.parametrize("metadata", ["not-json", "[]"])
@pytest.mark.parametrize("node", ["knowledge-points", "chapters"])
def test_legacy_invalid_metadata_does_not_break_deletion(client, seeded, metadata, node):
    with SessionLocal() as db:
        course = db.get(Course, seeded["course"].id)
        course.parse_meta = metadata
        db.commit()
    cid = seeded["course"].id
    item_id = seeded["point"].id if node == "knowledge-points" else seeded["chapter"].id
    assert source(client, cid)["available"] is False
    assert client.delete(f"/api/v1/courses/{cid}/{node}/{item_id}").status_code == 200


def test_docx_deletion_commit_failure_restores_source_images_and_rows(client, docx_bytes, monkeypatch):
    course = imported(client, docx_bytes)
    cid = course["id"]
    preview, before = source(client, cid), snapshot()
    with SessionLocal() as db:
        def fail():
            raise RuntimeError("simulated deletion failure")
        monkeypatch.setattr(db, "commit", fail)
        with pytest.raises(RuntimeError, match="simulated deletion failure"):
            course_service.delete_course(db, cid)
    assert snapshot() == before
    assert source(client, cid) == preview


def test_stage_asset_does_not_commit_and_never_deletes_collision(client, seeded, monkeypatch):
    cid = seeded["course"].id
    owned_files, owned_dirs = [], []
    with SessionLocal() as db:
        def unexpected_commit():
            pytest.fail("stage_asset must not commit")
        monkeypatch.setattr(db, "commit", unexpected_commit)
        material = material_library.stage_asset(db, course_id=cid, data=PNG, filename="image.png", caption="描述",
                                               source_ref={"locations": []}, created_files=owned_files, created_dirs=owned_dirs)
        db.flush()
        with SessionLocal() as reader:
            assert reader.get(Material, material.id) is None
        db.rollback()
    assert len(owned_files) == 1 and owned_files[0].read_bytes() == PNG
    material_library.discard_staged_assets(owned_files, owned_dirs)
    assert not owned_files[0].exists()
    folder = settings.materials_dir / str(cid)
    folder.mkdir(exist_ok=True)
    existing = folder / ("a" * 32 + ".png")
    existing.write_bytes(b"untracked-user-file")
    class FixedId:
        hex = "a" * 32
    monkeypatch.setattr(material_library.uuid, "uuid4", lambda: FixedId())
    owned_files, owned_dirs = [], []
    with SessionLocal() as db:
        with pytest.raises(FileExistsError):
            material_library.stage_asset(db, course_id=cid, data=PNG, filename="image.png",
                                         created_files=owned_files, created_dirs=owned_dirs)
        db.rollback()
    material_library.discard_staged_assets(owned_files, owned_dirs)
    assert owned_files == [] and owned_dirs == [] and existing.read_bytes() == b"untracked-user-file"


def test_failed_import_preserves_other_files_in_its_course_folder(client, docx_bytes, monkeypatch):
    created_sentinel = []
    real_stage = material_library.stage_asset
    before = snapshot()

    def stage_with_sentinel(db, **kwargs):
        folder = settings.materials_dir / str(kwargs["course_id"])
        folder.mkdir(parents=True, exist_ok=True)
        sentinel = folder / "user-notes.txt"
        sentinel.write_bytes(b"unrelated user notes")
        created_sentinel.append(sentinel)
        return real_stage(db, **kwargs)

    def fail_commit(db):
        raise RuntimeError("simulated import commit failure")

    monkeypatch.setattr(material_library, "stage_asset", stage_with_sentinel)
    monkeypatch.setattr(Session, "commit", fail_commit)
    assert upload(client, docx_bytes).status_code == 500
    assert len(created_sentinel) == 1 and created_sentinel[0].read_bytes() == b"unrelated user notes"
    counts, files = snapshot()
    assert counts == before[0]
    files.pop(created_sentinel[0])
    assert files == before[1]


def test_markdown_still_works_without_source_snapshot(client):
    response = client.post("/api/v1/courses/upload", files={"file": ("notes.md", "# 标题\n\n## 章节\n\n### 知识点\n\nuser_name = [n * 2 for n in values]".encode("utf-8"), "text/markdown")})
    assert response.status_code == 201, response.text
    course = response.json()["data"]
    assert course["sourceType"] == "markdown" and source(client, course["id"])["available"] is False
    assert client.post(f"/api/v1/courses/{course['id']}/confirm").status_code == 200
    with SessionLocal() as db:
        point = db.get(KnowledgePoint, points(course)[0]["id"])
        context = teaching_prompt.build_context_block(point.chapter.course, point.chapter, point)
        assert "user_name = [n * 2 for n in values]" in context and "[教材来源]" not in context

@pytest.mark.parametrize("first_kind,second_kind,same_chapter", [
    ("point", "point", True),
    ("point", "point", False),
    ("point", "chapter", False),
    ("chapter", "point", False),
    ("chapter", "chapter", False),
])
def test_interleaved_deletions_do_not_restore_sources_on_reused_ids(
    client, first_kind, second_kind, same_chapter,
):
    doc = Document()
    for number in range(1, 4):
        doc.add_heading(f"来源知识点 {number}", 2 if same_chapter else 1)
        doc.add_paragraph(f"必须只属于原知识点的来源正文 {number}")
    stream = io.BytesIO()
    doc.save(stream)
    course = imported(client, stream.getvalue())
    cid = course["id"]
    original_points = points(course)
    assert len(original_points) == 3
    keep_id, first_id, second_id = [point["id"] for point in original_points]
    chapter_for_point = {
        point["id"]: chapter["id"]
        for chapter in course["chapters"] for point in chapter["knowledgePoints"]
    }

    def delete(db, kind, point_id):
        if kind == "point":
            course_service.delete_point(db, point_id, course_id=cid)
        else:
            course_service.delete_chapter(db, chapter_for_point[point_id], course_id=cid)

    with SessionLocal() as first, SessionLocal() as second:
        first_course, second_course = first.get(Course, cid), second.get(Course, cid)
        # Both independently checked-out SQLite connections cache the original
        # mapping before either writer commits. No thread timing is involved.
        assert first.connection().connection.driver_connection is not second.connection().connection.driver_connection
        original_meta = json.loads(first_course.parse_meta)
        assert json.loads(second_course.parse_meta) == original_meta
        assert set(original_meta["source_document"]["point_sources"]) == {str(p) for p in (keep_id, first_id, second_id)}
        delete(first, first_kind, first_id)
        assert json.loads(second_course.parse_meta) == original_meta
        # Other metadata committed after B's read must also survive B's delete.
        latest = json.loads(first_course.parse_meta)
        latest["concurrent_note"] = "保留另一个事务已提交的元数据"
        first_course.parse_meta = json.dumps(latest, ensure_ascii=False)
        first.commit()
        delete(second, second_kind, second_id)

    response = client.post(
        f"/api/v1/courses/{cid}/chapters/{chapter_for_point[keep_id]}/knowledge-points",
        json={"title": "手工新增且复用已删除 ID", "content": "这不是任何原始来源块的正文"},
    )
    assert response.status_code == 200, response.text
    added = next(point for point in points(response.json()["data"]) if point["id"] != keep_id)
    assert added["id"] == first_id  # Exercise SQLite rowid reuse, not just removal.
    preview = source(client, cid, pointId=added["id"])
    assert preview["blocks"] == [] and preview["total"] == 0
    with SessionLocal() as observer:
        current = json.loads(observer.get(Course, cid).parse_meta)
    expected = json.loads(json.dumps(original_meta))
    expected["source_document"]["point_sources"].pop(str(first_id))
    expected["source_document"]["point_sources"].pop(str(second_id))
    expected["concurrent_note"] = latest["concurrent_note"]
    assert current == expected


@pytest.mark.parametrize("node", ["point", "chapter"])
def test_source_mapping_removal_rolls_back_with_deletion(client, docx_bytes, monkeypatch, node):
    course = imported(client, docx_bytes)
    cid = course["id"]
    chapter = course["chapters"][-1]
    before = snapshot()
    with SessionLocal() as reader:
        original_meta = reader.get(Course, cid).parse_meta
    with SessionLocal() as db:
        def fail_commit():
            raise RuntimeError("simulated source deletion commit failure")
        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="simulated source deletion commit failure"):
            if node == "point":
                course_service.delete_point(db, chapter["knowledgePoints"][-1]["id"], course_id=cid)
            else:
                course_service.delete_chapter(db, chapter["id"], course_id=cid)
        db.rollback()
    assert snapshot() == before
    with SessionLocal() as reader:
        assert reader.get(Course, cid).parse_meta == original_meta

@pytest.mark.parametrize("mapping", ["absent", "empty"])
def test_manual_point_without_mapping_has_no_source_attribution(client, docx_bytes, mapping):
    from app.services.source_document import source_context

    course = imported(client, docx_bytes)
    cid, chapter_id = course["id"], course["chapters"][0]["id"]
    response = client.post(
        f"/api/v1/courses/{cid}/chapters/{chapter_id}/knowledge-points",
        json={"title": "手工知识点来源边界", "content": "仅使用用户手工添加的正文"},
    )
    assert response.status_code == 200, response.text
    added = next(point for point in points(response.json()["data"]) if point["title"] == "手工知识点来源边界")
    with SessionLocal() as db:
        row, point = db.get(Course, cid), db.get(KnowledgePoint, added["id"])
        if mapping == "empty":
            meta = json.loads(row.parse_meta)
            meta["source_document"]["point_sources"][str(point.id)] = []
            row.parse_meta = json.dumps(meta, ensure_ascii=False)
            db.commit()
        assert source_context(row, point) == ""
        context = teaching_prompt.build_context_block(row, point.chapter, point)
        assert "仅使用用户手工添加的正文" in context
        assert "[教材来源]" not in context
    preview = source(client, cid, pointId=added["id"])
    assert preview["blocks"] == [] and preview["total"] == 0
