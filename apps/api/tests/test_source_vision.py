import asyncio
import hashlib
import json
import pytest
from PIL import Image
from app.core.config import settings
from app.core.security import encrypt_secret
from app.core.response import ValidationError
from app.db.models import Material, ModelConfig
from app.services import source_vision
from app.services.vision import VisionResult
from app.services.teaching_prompt import build_context_block


class Provider:
    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail
    async def analyze_image(self, **kwargs):
        self.calls += 1
        assert kwargs["image"]
        if self.fail:
            raise RuntimeError("模型不支持图像输入")
        return VisionResult(content='{"explanation":"图中函数在原点处不连续。","regions":[]}', model="test-vision", raw_response={})


def setup_image(db, seeded):
    course, point = seeded["course"], seeded["point"]
    relative = f"materials/{course.id}/page.png"
    path = settings.data_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (10, 10), "white").save(path)
    material = Material(course_id=course.id, file_name="page.png", relative_path=relative, mime_type="image/png", kind="image", size_bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    config = ModelConfig(name=f"page-vision-{course.id}", base_url="https://example.test/v1", model_name="vision", api_key_cipher=encrypt_secret("test-only"), api_key_hint="****", api_key_scheme="test")
    db.add_all([material, config]); db.flush()
    course.source_type = "pdf"
    course.parse_meta = json.dumps({"source_document": {"schema_version": 1, "source_type": "pdf", "source_name": "page.pdf", "document_id": "test", "warnings": [], "point_sources": {str(point.id): ["page-2"]}, "blocks": [{"id": "page-2", "content": {"text": "函数图像"}, "source_location": {"page_number": 2, "quality": "ocr"}, "material_refs": [material.id]}]}})
    db.commit()
    return course, point, material, config


def test_explicit_analysis_bound_to_point_enters_teaching_context_and_survives_reload(db, seeded):
    course, point, image, config = setup_image(db, seeded)
    provider = Provider()
    assert source_vision.linked_analyses(course, point) == []
    assert provider.calls == 0
    result = asyncio.run(source_vision.analyze_page(db, course.id, point.id, material_id=image.id, model_config_id=config.id, provider=provider))
    assert result["status"] == "succeeded" and provider.calls == 1
    db.expire_all()
    text = build_context_block(course, point.chapter, point)
    assert "图中函数在原点处不连续" in text
    assert "PDF 第 2 页" in text
    assert "不是当前教师直接看图" in text
    # A removed/replaced source or deleted asset must invalidate context references.
    image.sha256 = "a" * 64
    db.commit()
    assert source_vision.linked_analyses(course, point) == []


def test_wrong_point_image_rejected_before_provider_and_failed_analysis_not_attached(db, seeded):
    course, point, image, config = setup_image(db, seeded)
    provider = Provider()
    with pytest.raises(ValidationError):
        asyncio.run(source_vision.analyze_page(db, course.id, point.id, material_id=image.id + 9999, model_config_id=config.id, provider=provider))
    assert provider.calls == 0
    with pytest.raises(RuntimeError):
        asyncio.run(source_vision.analyze_page(db, course.id, point.id, material_id=image.id, model_config_id=config.id, provider=Provider(fail=True)))
    assert source_vision.linked_analyses(course, point) == []


def test_hidden_page_analysis_not_used(db, seeded):
    from app.services.pdf_pages import save_selection
    course, point, image, config = setup_image(db, seeded)
    asyncio.run(source_vision.analyze_page(db, course.id, point.id, material_id=image.id, model_config_id=config.id, provider=Provider()))
    save_selection(db, course.id, revision=0, pages=[{"pageNumber": 2, "role": "cover", "included": False}])
    assert source_vision.linked_analyses(course, point) == []


def test_identical_page_images_keep_analysis_attached_to_requested_material(db, seeded):
    course, point, image, config = setup_image(db, seeded)
    duplicate = Material(course_id=course.id, file_name="same-page.png", relative_path=image.relative_path,
        mime_type=image.mime_type, kind="image", size_bytes=image.size_bytes, sha256=image.sha256)
    db.add(duplicate)
    db.commit()
    provider = Provider()
    from app.services import vision_analysis
    asyncio.run(vision_analysis.analyze_material(db, course_id=course.id, material_id=duplicate.id, model_config_id=config.id, provider=provider))
    result = asyncio.run(source_vision.analyze_page(db, course.id, point.id, material_id=image.id, model_config_id=config.id, provider=provider))
    assert result["materialId"] == image.id
    assert source_vision.linked_analyses(course, point)[0]["materialId"] == image.id


def test_page_excluded_during_vision_request_is_not_attached(db, seeded):
    from app.services import pdf_pages
    from app.core.response import ConflictError
    course, point, image, config = setup_image(db, seeded)
    class RacingProvider(Provider):
        async def analyze_image(self, **kwargs):
            result = await super().analyze_image(**kwargs)
            pdf_pages.save_selection(db, course.id, revision=0, pages=[{"pageNumber": 2, "role": "cover", "included": False}])
            return result
    with pytest.raises(ConflictError):
        asyncio.run(source_vision.analyze_page(db, course.id, point.id, material_id=image.id, model_config_id=config.id, provider=RacingProvider()))
    assert not json.loads(course.parse_meta)["source_document"].get("point_vision")
