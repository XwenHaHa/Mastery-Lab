"""Course-owned media storage; never trust client paths, MIME or material IDs.

Deletion stages files alongside the originals before a single DB commit. Ordinary
I/O/DB failures restore the files and roll back the rows. Historical activity JSON
is never rewritten. This is compensation, not a crash-atomic filesystem/DB commit.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath

from fastapi import UploadFile
from sqlalchemy import Integer, String, cast, func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db.models import AppSetting, Course, Material, TeachingActivityInstance
from .materials import MaterialError

logger = logging.getLogger(__name__)
CHUNK = 1024 * 1024
MAX_NAME_LEN = 160
HEADER_BYTES = 4096


def _safe_name(raw: str) -> str:
    # Handle Windows paths on every OS; this name is never used for storage.
    name = (raw or "asset").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "", name).strip().rstrip(". ") or "asset"
    if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", name.split(".")[0]):
        name = "_" + name
    if len(name) > MAX_NAME_LEN:
        suffix = Path(name).suffix
        name = name[: MAX_NAME_LEN - len(suffix)] + suffix if len(suffix) <= 10 else name[:MAX_NAME_LEN]
    return name


def _is_png(data: bytes) -> bool:
    return (
        len(data) >= 33 and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        and int.from_bytes(data[16:20], "big") > 0 and int.from_bytes(data[20:24], "big") > 0
    )


def _is_jpg(data: bytes) -> bool:
    return len(data) >= 12 and data.startswith(b"\xff\xd8\xff") and data[3] not in (0, 0xFF)


def _is_gif(data: bytes) -> bool:
    return (
        len(data) >= 13 and data[:6] in (b"GIF87a", b"GIF89a")
        and int.from_bytes(data[6:8], "little") > 0 and int.from_bytes(data[8:10], "little") > 0
    )


def _is_webp(data: bytes) -> bool:
    return (
        len(data) >= 20 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        and int.from_bytes(data[4:8], "little") >= 12 and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
    )


def _is_mp3(data: bytes) -> bool:
    if data.startswith(b"ID3"):
        return len(data) >= 10 and data[3] in (2, 3, 4) and all(byte < 128 for byte in data[6:10])
    return (
        len(data) >= 4 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
        and (data[1] >> 3) & 3 != 1 and (data[1] >> 1) & 3 != 0
        and data[2] >> 4 not in (0, 15) and (data[2] >> 2) & 3 != 3
    )


def _is_wav(data: bytes) -> bool:
    return (
        len(data) >= 36 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
        and int.from_bytes(data[4:8], "little") >= 28 and b"fmt " in data[12:]
    )


def _is_ogg(data: bytes) -> bool:
    return len(data) >= 27 and data.startswith(b"OggS\x00") and len(data) >= 27 + data[26]


def _is_ftyp(data: bytes) -> bool:
    return (
        len(data) >= 16 and data[4:8] == b"ftyp" and int.from_bytes(data[:4], "big") >= 16
        and data[8:12] in (b"isom", b"iso2", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1",
                            b"M4A ", b"M4B ", b"M4V ", b"MSNV", b"dash", b"qt  ")
    )


def _is_webm(data: bytes) -> bool:
    return data.startswith(b"\x1a\x45\xdf\xa3") and b"\x42\x82\x84webm" in data


# Extension -> canonical response MIME; never echo an untrusted Content-Type.
ALLOWED: dict[str, tuple[str, str, Callable[[bytes], bool]]] = {
    ".png": ("image", "image/png", _is_png),
    ".jpg": ("image", "image/jpeg", _is_jpg),
    ".jpeg": ("image", "image/jpeg", _is_jpg),
    ".gif": ("image", "image/gif", _is_gif),
    ".webp": ("image", "image/webp", _is_webp),
    ".mp3": ("audio", "audio/mpeg", _is_mp3),
    ".wav": ("audio", "audio/wav", _is_wav),
    ".ogg": ("audio", "audio/ogg", _is_ogg),
    ".m4a": ("audio", "audio/mp4", _is_ftyp),
    ".mp4": ("video", "video/mp4", _is_ftyp),
    ".webm": ("video", "video/webm", _is_webm),
}
MIME_ALIASES = {
    "image/jpeg": {"image/jpg", "image/pjpeg"},
    "audio/wav": {"audio/x-wav", "audio/wave", "audio/vnd.wave"},
    "audio/mpeg": {"audio/mp3"},
    "audio/ogg": {"application/ogg"},
    "audio/mp4": {"audio/m4a", "audio/x-m4a"},
}


def _require_course_id(course_id: int) -> None:
    if type(course_id) is not int or course_id <= 0:
        raise MaterialError("必须提供有效的课程上下文", status_code=422, code=2009)


def _relative_parts(relative_path: str) -> tuple[str, ...]:
    normalized = relative_path.replace("\\", "/")
    if (
        not normalized or PurePosixPath(normalized).is_absolute() or PureWindowsPath(normalized).drive
        or re.search(r'[\x00-\x1f\x7f<>:"|?*]', normalized)
        or any(part in ("", ".", "..") or part.endswith((".", " ")) for part in normalized.split("/"))
    ):
        raise MaterialError("素材路径无效", status_code=400, code=2001)
    return tuple(normalized.split("/"))


def _checked_path(path: Path) -> Path:
    # Anchor at the configured data root, not the resolved materials/course
    # directory: accepting a redirected course directory would bypass ownership.
    try:
        if path.resolve() != path:
            raise MaterialError("素材路径不允许链接或目录重定向", status_code=400, code=2001)
    except (OSError, RuntimeError, ValueError) as exc:
        raise MaterialError("素材路径无效", status_code=400, code=2001) from exc
    return path


def _course_folder(course_id: int) -> Path:
    _require_course_id(course_id)
    return _checked_path(settings.data_dir.resolve() / "materials" / str(course_id))


def _asset_path(relative_path: str, *, course_id: int) -> Path:
    _require_course_id(course_id)
    parts = _relative_parts(relative_path)
    if len(parts) != 3 or parts[:2] != ("materials", str(course_id)) or Path(parts[-1]).suffix.lower() not in ALLOWED:
        raise MaterialError("素材路径不属于当前课程", status_code=400, code=2001)
    return _checked_path(_course_folder(course_id) / parts[-1])


def absolute_path(relative_path: str, *, course_id: int) -> Path:
    path = _asset_path(relative_path, course_id=course_id)
    if not path.is_file():
        raise MaterialError("素材文件不存在，可能已被删除", status_code=404, code=2002)
    return path


def _asset_metadata(filename: str, caption: str, claimed: str = "") -> tuple:
    """Shared upload/import validation; never trust extension, caption or MIME."""
    display_name = _safe_name(filename)
    suffix = Path(display_name).suffix.lower()
    config = ALLOWED.get(suffix)
    if config is None:
        raise MaterialError("不支持的素材类型；支持 PNG/JPEG/GIF/WebP、MP3/WAV/OGG/M4A、MP4/WebM", status_code=415, code=2004)
    kind, mime_type, validator = config
    claimed = (claimed or "").split(";", 1)[0].strip().lower()
    if claimed not in {"", "application/octet-stream", mime_type} | MIME_ALIASES.get(mime_type, set()):
        raise MaterialError("声明的 MIME 类型与文件扩展名不匹配", status_code=415, code=2010)
    if not isinstance(caption, str) or len(caption) > 2000:
        raise MaterialError("素材说明不能超过 2000 字", status_code=422, code=2011)
    return display_name, suffix, kind, mime_type, validator


def _validate_asset_content(first: bytes, size: int, suffix: str, validator: Callable[[bytes], bool]) -> None:
    if size == 0:
        raise MaterialError("素材文件为空（0 字节）", status_code=400, code=2006)
    if size > settings.max_asset_bytes:
        raise MaterialError(f"素材超过 {settings.max_asset_bytes // (1024 * 1024)} MB 上限", status_code=413, code=2005)
    valid = validator(first)
    if suffix in (".wav", ".webp"):
        valid = valid and int.from_bytes(first[4:8], "little") + 8 <= size
    if suffix in (".mp4", ".m4a"):
        valid = valid and int.from_bytes(first[:4], "big") <= size
    if not valid:
        raise MaterialError("文件内容与扩展名不匹配，已拒绝保存", status_code=400, code=2007)


def stage_asset(
    db: Session, *, course_id: int, data: bytes, filename: str,
    caption: str = "", source_ref: dict | None = None,
    created_files: list[Path], created_dirs: list[Path],
) -> Material:
    """Write a validated asset WITHOUT committing/rolling back the caller's DB.

    The caller must commit the entire import once, or roll back its DB and call
    discard_staged_assets. Register a file immediately after exclusive creation
    (before writing), so even a partial disk write is operation-owned cleanup.
    """
    _require_course_id(course_id)
    if db.get(Course, course_id) is None:
        raise MaterialError("课程不存在", status_code=404, code=2003)
    display_name, suffix, kind, mime_type, validator = _asset_metadata(filename, caption)
    _validate_asset_content(data[:HEADER_BYTES], len(data), suffix, validator)
    serialized_ref = json.dumps(source_ref or {}, ensure_ascii=False)
    folder = _course_folder(course_id)
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        folder.mkdir()
    except FileExistsError:
        if not folder.is_dir():
            raise MaterialError("素材目录不可用", status_code=400, code=2001)
    else:
        created_dirs.append(folder)
    target = _checked_path(folder / f"{uuid.uuid4().hex}{suffix}")
    with target.open("xb") as handle:
        created_files.append(target)
        handle.write(data)
    material = Material(
        id=_material_id_high_water(db, allocate=True), course_id=course_id,
        file_name=display_name, relative_path=target.relative_to(settings.data_dir.resolve()).as_posix(),
        kind=kind, mime_type=mime_type, size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(), caption=caption, source_ref=serialized_ref,
    )
    db.add(material)
    return material


def discard_staged_assets(created_files: list[Path], created_dirs: list[Path]) -> None:
    """Best-effort compensation, never recursively delete a course directory."""
    for path in reversed(created_files):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.error("导入回滚时素材清理失败，请检查本地文件权限")
    for folder in reversed(created_dirs):
        try:
            folder.rmdir()  # Refuses to remove unrelated files, even in this folder.
        except OSError:
            pass


async def save_asset(db: Session, *, course_id: int, upload: UploadFile, caption: str = "") -> Material:
    target: Path | None = None
    committed = False
    created = False
    try:
        _require_course_id(course_id)
        if db.get(Course, course_id) is None:
            raise MaterialError("课程不存在", status_code=404, code=2003)
        display_name, suffix, kind, mime_type, validator = _asset_metadata(
            upload.filename or "", caption or "", upload.content_type or "",
        )
        folder = _course_folder(course_id)
        folder.mkdir(parents=True, exist_ok=True)
        target = _checked_path(folder / f"{uuid.uuid4().hex}{suffix}")
        digest = hashlib.sha256()
        size = 0
        first = b""
        with target.open("xb") as handle:
            created = True
            while chunk := await upload.read(CHUNK):
                first += chunk[: max(0, HEADER_BYTES - len(first))]
                size += len(chunk)
                if size > settings.max_asset_bytes:
                    raise MaterialError(f"素材超过 {settings.max_asset_bytes // (1024 * 1024)} MB 上限", status_code=413, code=2005)
                digest.update(chunk)
                handle.write(chunk)
        _validate_asset_content(first, size, suffix, validator)
        material = Material(
            id=_material_id_high_water(db, allocate=True),
            course_id=course_id, file_name=display_name,
            relative_path=target.relative_to(settings.data_dir.resolve()).as_posix(),
            mime_type=mime_type, kind=kind, size_bytes=size, sha256=digest.hexdigest(), caption=caption or "",
        )
        db.add(material)
        db.commit()
        committed = True
        db.refresh(material)
        return material
    except BaseException:
        db.rollback()
        if target is not None and created and not committed:
            target.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()



def _material_id_high_water(db: Session, *, allocate: bool = False) -> int:
    """SQLite rowids can be reused; preserve historical references without DDL.

    The existing settings table stores a monotonically increasing ID, including
    the largest legacy row before deletion. SQLite's atomic upsert also serializes
    concurrent allocators. The caller commits this together with the material row.
    """
    floor = db.scalar(select(func.max(Material.id))) or 0
    if db.get(AppSetting, "material_id_high_water") is None:
        # Bootstrap once without changing schema 9 or rewriting any history.
        # Walk nested diagram/media refs as well as top-level materials arrays.
        for raw in db.scalars(select(TeachingActivityInstance.definition_json)):
            try:
                pending = [json.loads(raw or "{}")]
            except (ValueError, RecursionError):
                continue
            while pending:
                node = pending.pop()
                if isinstance(node, dict):
                    for key, value in node.items():
                        if key in ("materialId", "material_id") and not isinstance(value, bool):
                            if isinstance(value, int) or (isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 19):
                                referenced = int(value)
                                if 0 < referenced < (1 << 63):
                                    floor = max(floor, referenced)
                        elif isinstance(value, (dict, list)):
                            pending.append(value)
                elif isinstance(node, list):
                    pending.extend(node)
    statement = insert(AppSetting).values(
        key="material_id_high_water", value=str(floor + int(allocate)),
    ).on_conflict_do_update(
        index_elements=[AppSetting.key],
        set_={
            "value": cast(func.max(cast(AppSetting.value, Integer), floor) + int(allocate), String),
            "updated_at": func.current_timestamp(),
        },
    ).returning(AppSetting.value)
    return int(db.scalar(statement))


def list_assets(db: Session, course_id: int) -> list[Material]:
    _require_course_id(course_id)
    return list(db.scalars(select(Material).where(Material.course_id == course_id).order_by(Material.id.desc())).all())


def get_asset(db: Session, material_id: int, *, course_id: int) -> Material:
    _require_course_id(course_id)
    material = db.scalar(select(Material).where(Material.id == material_id, Material.course_id == course_id))
    if material is None:
        raise MaterialError("素材不存在", status_code=404, code=2008)
    return material


def update_caption(db: Session, material_id: int, *, course_id: int, caption: str) -> Material:
    material = get_asset(db, material_id, course_id=course_id)
    if not isinstance(caption, str) or len(caption) > 2000:
        raise MaterialError("素材说明不能超过 2000 字", status_code=422, code=2011)
    material.caption = caption
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return material


@contextmanager
def _delete_files_transaction(db: Session, paths: list[Path]) -> Iterator[None]:
    """Stage -> mutate DB -> commit once -> purge; rollback restores staged files.

    Purge failures after commit leave an unreachable .pending-delete file and a
    warning, not an error falsely claiming the committed deletion was rolled back.
    Process termination or a failed restore needs manual recovery; no automatic
    startup cleanup is attempted because it could destroy still-referenced data.
    """
    staged: list[tuple[Path, Path]] = []
    try:
        for path in dict.fromkeys(paths):
            if not path.exists():
                continue  # A missing legacy file must not prevent removing its row.
            if not path.is_file():
                raise MaterialError("素材路径不是文件", status_code=400, code=2001)
            pending = path.with_name(f".{path.name}.{uuid.uuid4().hex}.pending-delete")
            try:
                path.rename(pending)
            except OSError as exc:
                raise MaterialError("文件正在使用或无法移动，请关闭占用程序后重试；删除未完成", status_code=409, code=2012) from exc
            staged.append((path, pending))
        yield
        db.commit()
    except BaseException:
        try:
            db.rollback()
        finally:
            for original, pending in reversed(staged):
                try:
                    pending.rename(original)
                except OSError:
                    logger.error("删除回滚时文件恢复失败，暂存文件已保留，需要手动恢复")
        raise
    for _, pending in staged:
        try:
            pending.unlink(missing_ok=True)
        except OSError:
            logger.warning("删除已提交，但暂存文件清理失败；需清理 .pending-delete 文件")
    for folder in {path.parent for path in paths}:
        try:
            folder.rmdir()  # Only remove the exact empty course/source directory.
        except OSError:
            pass


def delete_asset(db: Session, material_id: int, *, course_id: int) -> None:
    material = get_asset(db, material_id, course_id=course_id)
    path = _asset_path(material.relative_path, course_id=course_id)
    with _delete_files_transaction(db, [path]):
        _material_id_high_water(db)
        db.delete(material)


@contextmanager
def delete_course_assets(db: Session, course_id: int, *, source_file: str = "") -> Iterator[None]:
    """Join course DB deletion with media/source cleanup in one compensated commit."""
    materials = list_assets(db, course_id)
    paths = [_asset_path(row.relative_path, course_id=course_id) for row in materials]
    if source_file:
        parts = _relative_parts(source_file)
        if len(parts) != 3 or parts[0] != "courses":
            raise MaterialError("教材路径超出允许的数据目录", status_code=400, code=2001)
        # Legacy shared source references must remain available to other courses.
        source_path = _checked_path(settings.data_dir.resolve().joinpath(*parts))
        shared = False
        for relative in db.scalars(select(Course.source_file).where(Course.id != course_id, Course.source_file != "")):
            try:
                candidate = settings.data_dir.resolve().joinpath(*_relative_parts(relative))
                if candidate == source_path:
                    shared = True
                    break
            except MaterialError:
                continue
        if not shared:
            paths.append(source_path)
    with _delete_files_transaction(db, paths):
        # Reserve legacy historical refs before the course cascade removes them,
        # even when its last material row was deleted before this upgrade.
        _material_id_high_water(db)
        for material in materials:
            db.delete(material)
        yield


def payload(material: Material) -> dict:
    return {
        "id": material.id,
        "courseId": material.course_id,
        "fileName": material.file_name,
        "kind": material.kind,
        "mimeType": material.mime_type,
        "sizeBytes": material.size_bytes,
        "caption": material.caption,
        "url": f"{settings.api_prefix}/courses/{material.course_id}/materials/{material.id}/content",
        "createdAt": material.created_at.isoformat() if material.created_at else None,
    }


def material_ids_for_course(db: Session, course_id: int) -> set[int]:
    """Course-owned IDs for activity validation (no cross-course lookups)."""
    _require_course_id(course_id)
    return set(db.scalars(select(Material.id).where(Material.course_id == course_id)).all())


def resolve_material_refs(db: Session, material_ids: list[int], course_id: int) -> list[dict]:
    """Read-only metadata; missing/unsafe/foreign files get identical placeholders."""
    _require_course_id(course_id)
    unique = sorted({int(item) for item in material_ids if int(item) > 0})
    if not unique:
        return []
    rows = db.scalars(select(Material).where(Material.id.in_(unique), Material.course_id == course_id)).all()
    by_id = {row.id: row for row in rows}
    result: list[dict] = []
    for material_id in unique:
        material = by_id.get(material_id)
        if material is not None:
            try:
                absolute_path(material.relative_path, course_id=course_id)
            except (MaterialError, OSError):
                material = None
        if material is None:
            result.append({
                "materialId": material_id, "exists": False, "courseId": course_id,
                "fileName": "", "kind": "unknown", "mimeType": "", "caption": "", "url": "",
            })
        else:
            data = payload(material)
            result.append({
                "materialId": material.id, "exists": True,
                **{key: data[key] for key in ("courseId", "fileName", "kind", "mimeType", "caption", "url")},
            })
    return result
