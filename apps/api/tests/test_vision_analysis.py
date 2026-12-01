import asyncio
import hashlib
from pathlib import Path

from PIL import Image
import pytest

from app.core.config import settings
from app.core.security import encrypt_secret
from app.db.models import Material, ModelConfig
from app.services.materials import MaterialError
from app.services.vision import VisionResult
from app.services.vision_analysis import analyze_material


class FakeVisionProvider:
    def __init__(self):
        self.calls = 0

    async def analyze_image(self, **kwargs):
        self.calls += 1
        return VisionResult(
            content='{"explanation":"A diagram with one node.","regions":[{"label":"node","x":0.1,"y":0.1,"width":0.5,"height":0.5}]}',
            model="vision-test",
            raw_response={"choices": []},
        )


def test_material_vision_analysis_is_cached_and_force_reanalyzes(db, seeded):
    asyncio.run(_test_material_vision_analysis_is_cached_and_force_reanalyzes(db, seeded))


async def _test_material_vision_analysis_is_cached_and_force_reanalyzes(db, seeded):
    course = seeded["course"]
    relative = f"materials/{course.id}/vision-sample.png"
    path = settings.data_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), "white").save(path, format="PNG")
    image_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    material = Material(course_id=course.id, file_name="vision-sample.png", relative_path=relative,
        mime_type="image/png", kind="image", size_bytes=path.stat().st_size, sha256=image_hash)
    config = ModelConfig(name=f"vision-{course.id}", base_url="https://vision.example/v1", model_name="vision-model",
        api_key_cipher=encrypt_secret("fake-key"), api_key_hint="****", api_key_scheme="test")
    db.add_all([material, config])
    db.commit()
    db.refresh(material)
    provider = FakeVisionProvider()

    first = await analyze_material(db, course_id=course.id, material_id=material.id, model_config_id=config.id, provider=provider)
    cached = await analyze_material(db, course_id=course.id, material_id=material.id, model_config_id=config.id, provider=provider)
    forced = await analyze_material(db, course_id=course.id, material_id=material.id, model_config_id=config.id, force=True, provider=provider)

    assert provider.calls == 2
    assert first["explanation"] == "A diagram with one node."
    assert len(first["regions"]) == 1
    assert cached["cached"] is True
    assert forced["cached"] is False
    assert forced["id"] != first["id"]


def test_material_vision_analysis_enforces_course_ownership(db, seeded):
    course = seeded["course"]
    asyncio.run(_assert_cross_course_material_rejected(db, course.id))


async def _assert_cross_course_material_rejected(db, course_id):
    from app.db.models import Course
    from app.services.vision_analysis import analyze_material

    other = Course(title=f"other-{course_id}", status="active")
    db.add(other)
    db.flush()
    material = Material(course_id=other.id, file_name="x.png", relative_path=f"materials/{other.id}/x.png",
        mime_type="image/png", kind="image", size_bytes=1, sha256="f" * 64)
    config = ModelConfig(name=f"other-{other.id}", base_url="https://vision.example/v1", model_name="vision-model",
        api_key_cipher=encrypt_secret("fake-key"), api_key_hint="****", api_key_scheme="test")
    db.add_all([material, config])
    db.commit()
    with pytest.raises(MaterialError):
        await analyze_material(db, course_id=course_id, material_id=material.id, model_config_id=config.id)

def test_vision_request_accepts_frontend_camel_case():
    from app.api.v1.vision import VisionAnalyzeRequest

    request = VisionAnalyzeRequest.model_validate({"modelConfigId": 17, "prompt": "Explain"})
    assert request.model_config_id == 17

class FailingVisionProvider:
    async def analyze_image(self, **kwargs):
        raise RuntimeError("visual input is not supported")


def test_failed_analysis_is_persisted_and_retryable(db, seeded):
    asyncio.run(_test_failed_analysis_is_persisted_and_retryable(db, seeded))


async def _test_failed_analysis_is_persisted_and_retryable(db, seeded):
    from app.db.models import VisionAnalysis

    course = seeded["course"]
    relative = f"materials/{course.id}/retry-sample.png"
    path = settings.data_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (3, 3), "white").save(path, format="PNG")
    material = Material(course_id=course.id, file_name="retry-sample.png", relative_path=relative,
        mime_type="image/png", kind="image", size_bytes=path.stat().st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    config = ModelConfig(name=f"retry-{course.id}", base_url="https://vision.example/v1", model_name="vision-model",
        api_key_cipher=encrypt_secret("fake-key"), api_key_hint="****", api_key_scheme="test")
    db.add_all([material, config])
    db.commit()

    with pytest.raises(RuntimeError):
        await analyze_material(db, course_id=course.id, material_id=material.id, model_config_id=config.id, provider=FailingVisionProvider())
    row = db.query(VisionAnalysis).filter_by(material_id=material.id).one()
    assert row.status == "failed"
    assert "fake-key" not in row.error_message

    result = await analyze_material(db, course_id=course.id, material_id=material.id, model_config_id=config.id, provider=FakeVisionProvider())
    assert result["status"] == "succeeded"

def test_vision_api_route_accepts_frontend_request_and_returns_result(client, monkeypatch):
    from app.api.v1 import vision

    async def fake_analyze(*args, **kwargs):
        return {"id": 5, "materialId": 8, "modelConfigId": 2, "modelName": "vision-test",
            "status": "succeeded", "explanation": "A chart", "regions": [], "errorMessage": "",
            "cached": False, "createdAt": "2026-12-01T00:00:00Z"}

    monkeypatch.setattr(vision.vision_analysis, "analyze_material", fake_analyze)
    response = client.post("/api/v1/courses/4/materials/8/vision", json={"modelConfigId": 2, "prompt": "What is shown?"})

    assert response.status_code == 200
    assert response.json()["data"]["explanation"] == "A chart"