"""P1.7-A material isolation and rollback tests; only disposable fixture data."""

from __future__ import annotations

import asyncio
import json
from io import BytesIO
from pathlib import Path

import pytest
from sqlalchemy import select
from starlette.datastructures import Headers, UploadFile

from app.core.config import settings
from app.db.models import Course, Material, TeachingActivityInstance
from app.services import course_service, material_library
from app.services.materials import MaterialError
from test_materials import PNG_1PX, _upload


def _stored(client, db, seeded, **kwargs):
    response = _upload(client, seeded["course"].id, **kwargs)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    row = db.get(Material, data["id"])
    return data, row, settings.data_dir / row.relative_path


def _other_course(db):
    course = Course(title="Another course", status="active")
    db.add(course)
    db.commit()
    return course


def _url(course_id, material_id, suffix=""):
    return f"/api/v1/courses/{course_id}/materials/{material_id}{suffix}"


@pytest.mark.parametrize("method,suffix", [("GET", ""), ("GET", "/content"), ("DELETE", "")])
def test_legacy_requires_course_context(client, db, seeded, method, suffix):
    data, row, path = _stored(client, db, seeded)
    response = client.request(method, f"/api/v1/materials/{row.id}{suffix}")
    assert response.status_code == 422
    assert path.read_bytes() == PNG_1PX
    assert client.get(data["url"]).status_code == 200


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("method,suffix", [("GET", ""), ("GET", "/content"), ("DELETE", "")])
def test_wrong_course_is_indistinguishable_from_missing(client, db, seeded, legacy, method, suffix):
    _, row, path = _stored(client, db, seeded)
    other = _other_course(db)
    url = f"/api/v1/materials/{row.id}{suffix}?course_id={other.id}" if legacy else _url(other.id, row.id, suffix)
    response = client.request(method, url)
    assert response.status_code == 404
    missing = url.replace(f"materials/{row.id}", "materials/999999999")
    assert response.json() == client.request(method, missing).json()
    assert path.read_bytes() == PNG_1PX
    db.expire_all()
    assert db.get(Material, row.id) is not None


def test_scoped_read_and_legacy_explicit_context_work(client, db, seeded):
    data, row, _ = _stored(client, db, seeded)
    course_id, material_id = row.course_id, row.id
    assert data["url"] == _url(course_id, material_id, "/content")
    for url in (_url(course_id, material_id), f"/api/v1/materials/{material_id}?course_id={course_id}"):
        response = client.get(url)
        assert response.status_code == 200
        assert response.json()["data"] == data
    content = client.get(f"/api/v1/materials/{material_id}/content?course_id={course_id}")
    assert content.content == PNG_1PX
    assert content.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in content.headers["cache-control"]
    assert client.delete(f"/api/v1/materials/{material_id}?course_id={course_id}").status_code == 200


def test_service_requires_ownership_context(client, db, seeded):
    _, row, _ = _stored(client, db, seeded)
    for fn in (material_library.get_asset, material_library.delete_asset):
        with pytest.raises(TypeError):
            fn(db, row.id)
        for course_id in (_other_course(db).id, None, 0):
            with pytest.raises(MaterialError):
                fn(db, row.id, course_id=course_id)


def test_caption_patch_is_scoped_and_validated(client, db, seeded):
    _, row, path = _stored(client, db, seeded)
    url = _url(row.course_id, row.id)
    other = _other_course(db)
    assert client.patch(_url(other.id, row.id), json={"caption": "leak"}).status_code == 404
    for body in ({}, {"caption": "x" * 2001}, {"caption": None}, {"caption": "ok", "url": "https://evil.invalid/"}):
        assert client.patch(url, json=body).status_code == 422
    updated = client.patch(url, json={"caption": "Updated caption"})
    assert updated.status_code == 200
    assert updated.json()["data"]["caption"] == "Updated caption"
    assert updated.json()["data"]["url"] == url + "/content"
    assert path.read_bytes() == PNG_1PX
    assert client.patch(url, json={"caption": ""}).status_code == 200


@pytest.mark.parametrize("mime", ["text/html", "image/jpeg", "image/svg+xml", "application/javascript"])
def test_upload_rejects_mime_mismatch_without_artifacts(client, db, seeded, mime):
    response = _upload(client, seeded["course"].id, mime=mime)
    assert response.status_code == 415
    assert material_library.list_assets(db, seeded["course"].id) == []
    folder = settings.materials_dir / str(seeded["course"].id)
    assert not folder.exists() or not list(folder.iterdir())


@pytest.mark.parametrize("mime", ["application/octet-stream", "IMAGE/PNG", "image/png; charset=binary"])
def test_upload_accepts_generic_or_normalized_mime(client, seeded, mime):
    assert _upload(client, seeded["course"].id, mime=mime).status_code == 201


@pytest.mark.parametrize("name,body,mime", [
    ("bad.gif", b"GIF8<script>alert(1)</script>", "image/gif"),
    ("bad.mp4", b"\x00\x00\x00\x00ftyp<script>", "video/mp4"),
    ("bad.mp3", b"\xff\xff<html>", "audio/mpeg"),
    ("bad.webp", b"RIFF\x00\x00\x00\x00WEBP", "image/webp"),
    ("short.png", b"\x89PNG\r\n\x1a\n", "image/png"),
])
def test_rejects_truncated_or_invalid_container_headers(client, seeded, name, body, mime):
    assert _upload(client, seeded["course"].id, name=name, content=body, mime=mime).status_code == 400


def test_streamed_size_limit_and_no_partial_file(client, db, seeded, monkeypatch):
    course_id = seeded["course"].id
    monkeypatch.setattr(settings, "max_asset_bytes", len(PNG_1PX))
    monkeypatch.setattr(material_library, "CHUNK", 11)
    assert _upload(client, course_id).status_code == 201
    before = list(material_library.list_assets(db, course_id))
    folder = settings.materials_dir / str(course_id)
    paths = set(folder.iterdir())
    response = _upload(client, course_id, content=PNG_1PX + b"extra")
    assert response.status_code == 413
    assert set(folder.iterdir()) == paths
    assert len(material_library.list_assets(db, course_id)) == len(before)


@pytest.mark.parametrize("raw", ["../folder/diagram.png", "..\\folder\\diagram.png", "x\x00\r\n.png", "CON.png", "evil:stream.png", "a" * 250 + ".png"])
def test_file_names_are_display_only_and_sanitized(raw):
    name = material_library._safe_name(raw)
    assert len(name) <= material_library.MAX_NAME_LEN
    assert name.lower().endswith(".png")
    assert not any(char in name for char in '<>:"/\\|?*\x00\r\n')
    assert name.split(".")[0].upper() not in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}


def test_upload_closes_rejected_file(db, seeded):
    upload = UploadFile(BytesIO(b"x"), filename="bad.svg", headers=Headers({"content-type": "image/svg+xml"}))
    with pytest.raises(MaterialError):
        asyncio.run(material_library.save_asset(db, course_id=seeded["course"].id, upload=upload))
    assert upload.file.closed


def test_resolver_never_exposes_foreign_metadata_and_checks_files(client, db, seeded):
    data, own, path = _stored(client, db, seeded)
    other = _other_course(db)
    foreign = _upload(client, other.id, name="private.png", caption="private caption").json()["data"]
    rows = material_library.resolve_material_refs(db, [own.id, foreign["id"], own.id, 999999999], own.course_id)
    by_id = {item["materialId"]: item for item in rows}
    assert len(rows) == 3
    assert by_id[own.id]["exists"] is True
    assert by_id[own.id]["url"] == _url(own.course_id, own.id, "/content")
    for material_id in (foreign["id"], 999999999):
        item = by_id[material_id]
        assert item["exists"] is False
        assert item["courseId"] == own.course_id
        assert item["fileName"] == item["caption"] == item["url"] == ""
    path.unlink()
    assert material_library.resolve_material_refs(db, [own.id], own.course_id)[0]["exists"] is False


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("path_kind", ["foreign", "traversal", "absolute", "outside", "ads"])
def test_corrupt_paths_cannot_read_or_delete_files(client, db, seeded, legacy, path_kind):
    _, row, original = _stored(client, db, seeded)
    other = _other_course(db)
    foreign_data = _upload(client, other.id).json()["data"]
    foreign = db.get(Material, foreign_data["id"])
    foreign_path = settings.data_dir / foreign.relative_path
    paths = {
        "foreign": foreign.relative_path,
        "traversal": f"materials/{row.course_id}/../{other.id}/{foreign_path.name}",
        "absolute": str(foreign_path.resolve()),
        "outside": "materials/../../outside.txt",
        "ads": row.relative_path + ":payload",
    }
    row.relative_path = paths[path_kind]
    db.commit()
    base = f"/api/v1/materials/{row.id}" if legacy else _url(row.course_id, row.id)
    params = {"course_id": row.course_id} if legacy else {}
    assert client.get(base + "/content", params=params).status_code in (400, 404)
    assert material_library.resolve_material_refs(db, [row.id], row.course_id)[0]["exists"] is False
    assert client.delete(base, params=params).status_code in (400, 404)
    db.expire_all()
    assert db.get(Material, row.id) is not None
    assert original.read_bytes() == foreign_path.read_bytes() == PNG_1PX


def test_missing_file_deletion_keeps_activity_history(client, db, seeded):
    _, material, path = _stored(client, db, seeded)
    material_id, course_id = material.id, material.course_id
    definition = json.dumps({"content": [{"kind": "image", "materialId": material_id}]})
    instance = TeachingActivityInstance(
        session_id=seeded["session"].id, course_id=course_id,
        knowledge_point_id=seeded["point"].id, stage="CHECK", activity_type="IMAGE_ANALYSIS",
        definition_json=definition, result_json='{"evaluation":"CORRECT"}', status="COMPLETED",
    )
    db.add(instance)
    db.commit()
    instance_id = instance.id
    path.unlink()
    assert client.delete(_url(course_id, material_id)).status_code == 200
    db.expire_all()
    assert db.get(Material, material_id) is None
    saved = db.get(TeachingActivityInstance, instance_id)
    assert saved.definition_json == definition
    assert saved.result_json == '{"evaluation":"CORRECT"}'
    assert material_library.resolve_material_refs(db, [material_id], course_id)[0]["exists"] is False


def test_upload_commit_failure_removes_new_file(db, seeded, monkeypatch):
    def fail():
        raise RuntimeError("injected commit failure")
    monkeypatch.setattr(db, "commit", fail)
    upload = UploadFile(BytesIO(PNG_1PX), filename="dot.png", headers=Headers({"content-type": "image/png"}))
    with pytest.raises(RuntimeError, match="injected commit"):
        asyncio.run(material_library.save_asset(db, course_id=seeded["course"].id, upload=upload))
    folder = settings.materials_dir / str(seeded["course"].id)
    assert not folder.exists() or not list(folder.iterdir())


def test_upload_refresh_failure_does_not_remove_committed_file(db, seeded, monkeypatch):
    def fail(*args):
        raise RuntimeError("injected refresh failure")
    monkeypatch.setattr(db, "refresh", fail)
    upload = UploadFile(BytesIO(PNG_1PX), filename="dot.png", headers=Headers({"content-type": "image/png"}))
    try:
        asyncio.run(material_library.save_asset(db, course_id=seeded["course"].id, upload=upload))
    except RuntimeError:
        pass
    rows = material_library.list_assets(db, seeded["course"].id)
    assert len(rows) == 1
    assert (settings.data_dir / rows[0].relative_path).read_bytes() == PNG_1PX


def test_delete_commit_failure_restores_file(client, db, seeded, monkeypatch):
    _, row, path = _stored(client, db, seeded)
    material_id, course_id = row.id, row.course_id
    def fail():
        raise RuntimeError("injected commit failure")
    monkeypatch.setattr(db, "commit", fail)
    with pytest.raises(RuntimeError, match="injected commit"):
        material_library.delete_asset(db, material_id, course_id=course_id)
    assert db.get(Material, material_id) is not None
    assert path.read_bytes() == PNG_1PX
    assert list(path.parent.iterdir()) == [path]


def test_delete_locked_file_keeps_row(client, db, seeded, monkeypatch):
    _, row, path = _stored(client, db, seeded)
    material_id, course_id = row.id, row.course_id
    rename = Path.rename
    def locked(self, target):
        if self.resolve() == path.resolve():
            raise PermissionError("injected locked file")
        return rename(self, target)
    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(MaterialError) as caught:
        material_library.delete_asset(db, material_id, course_id=course_id)
    assert caught.value.status_code == 409
    assert db.get(Material, material_id) is not None
    assert path.read_bytes() == PNG_1PX


def _with_source(db, seeded):
    course = seeded["course"]
    source = settings.courses_dir / f"test-{course.id}" / "lesson.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Original lesson", encoding="utf-8")
    course.source_file = source.relative_to(settings.data_dir).as_posix()
    db.commit()
    return source


def test_course_delete_commits_once_and_cleans_sources(client, db, seeded, monkeypatch):
    _, row, path = _stored(client, db, seeded)
    course_id, material_id = row.course_id, row.id
    source = _with_source(db, seeded)
    commit = db.commit
    calls = []
    def counted():
        calls.append(1)
        return commit()
    monkeypatch.setattr(db, "commit", counted)
    course_service.delete_course(db, course_id)
    assert calls == [1]
    assert not path.exists() and not source.exists()
    assert not path.parent.exists() and not source.parent.exists()
    db.expire_all()
    assert db.get(Course, course_id) is None
    assert db.get(Material, material_id) is None


def test_course_delete_failure_rolls_back_rows_and_all_files(client, db, seeded, monkeypatch):
    _, row, path = _stored(client, db, seeded)
    _, second, second_path = _stored(client, db, seeded)
    course_id, material_id, second_id = row.course_id, row.id, second.id
    source = _with_source(db, seeded)
    commit = db.commit
    def fail_course_commit():
        # Catch the old two-commit implementation without failing its first material commit.
        if any(isinstance(item, Course) for item in db.deleted):
            raise RuntimeError("injected course commit failure")
        return commit()
    monkeypatch.setattr(db, "commit", fail_course_commit)
    with pytest.raises(RuntimeError, match="injected course commit"):
        course_service.delete_course(db, course_id)
    db.rollback()
    assert db.get(Course, course_id) is not None
    assert db.get(Material, material_id) is not None
    assert db.get(Material, second_id) is not None
    assert path.read_bytes() == second_path.read_bytes() == PNG_1PX
    assert source.read_text(encoding="utf-8") == "# Original lesson"
    assert set(path.parent.iterdir()) == {path, second_path}


def test_course_delete_source_lock_restores_materials(client, db, seeded, monkeypatch):
    _, row, path = _stored(client, db, seeded)
    source = _with_source(db, seeded)
    course_id, material_id = row.course_id, row.id
    rename = Path.rename
    def locked(self, target):
        if self.resolve() == source.resolve():
            raise PermissionError("injected source lock")
        return rename(self, target)
    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(Exception):
        course_service.delete_course(db, course_id)
    db.rollback()
    assert db.get(Course, course_id) is not None
    assert db.get(Material, material_id) is not None
    assert path.read_bytes() == PNG_1PX
    assert source.read_text(encoding="utf-8") == "# Original lesson"


def test_upload_name_collision_never_removes_existing_file(client, db, seeded, monkeypatch):
    from types import SimpleNamespace
    _, row, path = _stored(client, db, seeded)
    monkeypatch.setattr(material_library.uuid, "uuid4", lambda: SimpleNamespace(hex=path.stem))
    upload = UploadFile(BytesIO(PNG_1PX), filename="dot.png", headers=Headers({"content-type": "image/png"}))
    with pytest.raises(FileExistsError):
        asyncio.run(material_library.save_asset(db, course_id=row.course_id, upload=upload))
    assert path.read_bytes() == PNG_1PX
    assert db.get(Material, row.id) is not None


def test_deleted_id_is_not_reused_by_future_uploads(client, db, seeded):
    _, row, _ = _stored(client, db, seeded)
    course_id, old_id = row.course_id, row.id
    definition = json.dumps({"content": [{"kind": "image", "materialId": old_id}]})
    instance = TeachingActivityInstance(
        session_id=seeded["session"].id, course_id=course_id,
        knowledge_point_id=seeded["point"].id, stage="CHECK", activity_type="IMAGE_ANALYSIS",
        definition_json=definition, status="COMPLETED",
    )
    db.add(instance)
    db.commit()
    assert client.delete(_url(course_id, old_id)).status_code == 200
    new_data, _, _ = _stored(client, db, seeded)
    assert new_data["id"] > old_id
    assert material_library.resolve_material_refs(db, [old_id], course_id)[0]["exists"] is False
    assert db.get(TeachingActivityInstance, instance.id).definition_json == definition


def test_shared_legacy_source_is_not_deleted(client, db, seeded):
    source = _with_source(db, seeded)
    other = _other_course(db)
    other.source_file = seeded["course"].source_file.replace("/", "\\")
    db.commit()
    course_service.delete_course(db, seeded["course"].id)
    assert source.read_text(encoding="utf-8") == "# Original lesson"
    assert db.get(Course, other.id) is not None


def test_postcommit_purge_failure_is_logged_and_file_not_served(client, db, seeded, monkeypatch, caplog):
    _, row, path = _stored(client, db, seeded)
    course_id, material_id = row.course_id, row.id
    unlink = Path.unlink
    def locked(self, *args, **kwargs):
        if self.name.endswith(".pending-delete"):
            raise PermissionError("injected purge failure")
        return unlink(self, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", locked)
    material_library.delete_asset(db, material_id, course_id=course_id)
    assert db.get(Material, material_id) is None
    assert not path.exists()
    pending = list(path.parent.glob("*.pending-delete"))
    assert len(pending) == 1 and pending[0].read_bytes() == PNG_1PX
    assert any(record.levelname == "WARNING" for record in caplog.records)
    assert client.get(_url(course_id, material_id, "/content")).status_code == 404
    with pytest.raises(MaterialError):
        material_library.absolute_path(pending[0].relative_to(settings.data_dir).as_posix(), course_id=course_id)


def test_corrupt_course_source_aborts_without_deleting_anything(client, db, seeded):
    _, row, path = _stored(client, db, seeded)
    course_id, material_id = row.course_id, row.id
    seeded["course"].source_file = "courses/../../outside.txt"
    db.commit()
    assert client.delete(f"/api/v1/courses/{course_id}").status_code == 400
    db.expire_all()
    assert db.get(Course, course_id) is not None
    assert db.get(Material, material_id) is not None
    assert path.read_bytes() == PNG_1PX


def test_course_directory_redirect_is_rejected_before_upload(db, seeded, monkeypatch):
    folder = settings.data_dir.resolve() / "materials" / str(seeded["course"].id)
    resolve = Path.resolve
    def redirected(self, *args, **kwargs):
        if self == folder:
            return folder.parent / "another-course"
        return resolve(self, *args, **kwargs)
    monkeypatch.setattr(Path, "resolve", redirected)
    upload = UploadFile(BytesIO(PNG_1PX), filename="dot.png", headers=Headers({"content-type": "image/png"}))
    with pytest.raises(MaterialError) as caught:
        asyncio.run(material_library.save_asset(db, course_id=seeded["course"].id, upload=upload))
    assert caught.value.status_code == 400
    assert not folder.exists()
    assert upload.file.closed


def test_legacy_untrusted_mime_is_not_returned_as_active_content(client, db, seeded):
    data, row, _ = _stored(client, db, seeded)
    row.mime_type = "text/html"
    db.commit()
    response = client.get(data["url"])
    assert response.headers["content-type"].startswith("image/png")
    assert response.headers["x-content-type-options"] == "nosniff"


def test_real_wav_and_gif_are_still_supported(client, seeded):
    import base64
    import wave
    audio = BytesIO()
    with wave.open(audio, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 80)
    gif = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
    for name, content, mime in (("tone.wav", audio.getvalue(), "audio/x-wav"), ("dot.gif", gif, "image/gif")):
        result = _upload(client, seeded["course"].id, name=name, content=content, mime=mime)
        assert result.status_code == 201, result.text
        assert client.get(result.json()["data"]["url"]).content == content


def test_first_id_reservation_accounts_for_deleted_legacy_history(client, db, seeded):
    from app.db.models import AppSetting
    marker = db.get(AppSetting, "material_id_high_water")
    if marker:
        db.delete(marker)
    previous_id = max([row.id for row in db.scalars(select(Material))] or [0]) + 1000
    definition = json.dumps({"content": [{"kind": "diagram", "payload": {"image": {"materialId": previous_id}}}]})
    instance = TeachingActivityInstance(
        session_id=seeded["session"].id, course_id=seeded["course"].id,
        knowledge_point_id=seeded["point"].id, stage="CHECK", activity_type="DIAGRAM_WALKTHROUGH",
        definition_json=definition, status="COMPLETED",
    )
    db.add(instance)
    db.commit()
    data, _, _ = _stored(client, db, seeded)
    assert data["id"] > previous_id
    assert client.get(_url(seeded["course"].id, previous_id, "/content")).status_code == 404
    assert material_library.resolve_material_refs(db, [previous_id], seeded["course"].id)[0]["exists"] is False
    assert db.get(TeachingActivityInstance, instance.id).definition_json == definition


def test_course_deletion_preserves_reserved_material_ids(client, db, seeded):
    data, row, _ = _stored(client, db, seeded)
    course_id, old_id = row.course_id, row.id
    assert client.delete(f"/api/v1/courses/{course_id}").status_code == 200
    db.expunge_all()  # The API deleted rows through a separate Session.
    other = _other_course(db)
    uploaded = _upload(client, other.id)
    assert uploaded.status_code == 201
    assert uploaded.json()["data"]["id"] > old_id
    assert client.get(data["url"]).status_code == 404


def test_material_id_reservations_are_serialized_and_transactional(db):
    from app.db import SessionLocal
    first = material_library._material_id_high_water(db, allocate=True)
    second = material_library._material_id_high_water(db, allocate=True)
    assert second == first + 1
    db.commit()
    with SessionLocal() as other:
        third = material_library._material_id_high_water(other, allocate=True)
        assert third == second + 1
        other.rollback()
    # Rolled-back IDs were never published or referenced and can be reserved again.
    assert material_library._material_id_high_water(db, allocate=True) == third
    db.rollback()


def test_deleting_legacy_course_without_assets_reserves_historical_ids(client, db, seeded):
    from app.db.models import AppSetting
    marker = db.get(AppSetting, "material_id_high_water")
    if marker:
        db.delete(marker)
    historical_id = max([row.id for row in db.scalars(select(Material))] or [0]) + 2000
    instance = TeachingActivityInstance(
        session_id=seeded["session"].id, course_id=seeded["course"].id,
        knowledge_point_id=seeded["point"].id, stage="CHECK", activity_type="IMAGE_ANALYSIS",
        definition_json=json.dumps({"materials": [{"material_id": str(historical_id)}]}),
        status="COMPLETED",
    )
    db.add(instance)
    db.commit()
    course_service.delete_course(db, seeded["course"].id)
    db.expunge_all()
    other = _other_course(db)
    response = _upload(client, other.id)
    assert response.status_code == 201
    assert response.json()["data"]["id"] > historical_id


def test_concurrent_id_reservations_cannot_reuse_ids(db):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app.db import SessionLocal
    barrier = Barrier(4)
    def reserve():
        with SessionLocal() as session:
            barrier.wait(timeout=5)
            value = material_library._material_id_high_water(session, allocate=True)
            session.commit()
            return value
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(reserve) for _ in range(4)]
        values = [future.result(timeout=10) for future in futures]
    assert len(set(values)) == 4
    assert max(values) - min(values) == 3
