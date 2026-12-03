from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import decrypt_secret
from ..db.models import Material, ModelConfig, VisionAnalysis
from . import material_library
from .vision import OpenAICompatibleVisionProvider, parse_analysis

PROMPT_VERSION = "p31-v1"
MAX_IMAGE_PIXELS = 40_000_000
DEFAULT_PROMPT = "作为耐心的技术老师，解释图片的整体内容、关键元素及其关系，并提出一个引导学生观察的问题。严格仅返回 JSON 对象，不要附加 Markdown 代码围栏；对象字段为 explanation（面向学生的讲解文本）和 regions（数组，每项含 label、x、y、width、height）。区域坐标必须是 0 到 1 的原图归一化估算；不确定或无法定位时 regions 返回空数组。只依据图片可见内容作答。"


def _cache_key(material: Material, config: ModelConfig, prompt: str) -> str:
    parts = (material.sha256, str(config.id), config.base_url, config.model_name, config.updated_at.isoformat(), PROMPT_VERSION, prompt)
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def _payload(row: VisionAnalysis, *, cached: bool) -> dict[str, Any]:
    return {
        "id": row.id,
        "materialId": row.material_id,
        "modelConfigId": row.model_config_id,
        "modelName": row.model_name,
        "status": row.status,
        "explanation": row.explanation,
        "regions": json.loads(row.regions_json or "[]"),
        "errorMessage": row.error_message,
        "cached": cached,
        "createdAt": row.created_at,
    }


async def analyze_material(
    session: Session, *, course_id: int, material_id: int, model_config_id: int,
    prompt: str = "", force: bool = False,
    provider: OpenAICompatibleVisionProvider | None = None,
) -> dict[str, Any]:
    material = material_library.get_asset(session, material_id, course_id=course_id)
    if material.kind != "image":
        raise ValueError("仅支持分析图片素材")
    config = session.get(ModelConfig, model_config_id)
    if config is None:
        raise ValueError("所选模型配置不存在")
    learner_question = prompt.strip()
    effective_prompt = f"{DEFAULT_PROMPT}\n学生问题：{learner_question}" if learner_question else DEFAULT_PROMPT
    if len(effective_prompt) > 4000:
        raise ValueError("图片问题不能超过 4000 字")
    cache_key = _cache_key(material, config, effective_prompt)
    existing = session.scalar(select(VisionAnalysis).where(VisionAnalysis.cache_key == cache_key, VisionAnalysis.material_id == material.id).order_by(VisionAnalysis.id.desc()))
    if existing and existing.status == "succeeded" and not force:
        return _payload(existing, cached=True)

    path = material_library.absolute_path(material.relative_path, course_id=course_id)
    image = path.read_bytes()
    try:
        with Image.open(path) as decoded:
            decoded.verify()
        with Image.open(path) as decoded:
            width, height = decoded.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise ValueError("图片尺寸超过安全上限（4000 万像素）")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("图片无法解码或已损坏") from exc

    row = existing if existing and existing.status == "failed" else VisionAnalysis(
        material_id=material.id, model_config_id=config.id, model_name=config.model_name,
        image_sha256=material.sha256, prompt_version=PROMPT_VERSION, cache_key=cache_key,
        prompt=effective_prompt, status="pending",
    )
    row.status = "pending"
    row.error_message = ""
    session.add(row)
    session.commit()
    session.refresh(row)
    try:
        result = await (provider or OpenAICompatibleVisionProvider()).analyze_image(
            base_url=config.base_url, model_name=config.model_name,
            api_key=decrypt_secret(config.api_key_cipher), image=image,
            mime_type=material.mime_type, prompt=f"{effective_prompt}\n教材说明：{material.caption}".strip(),
        )
        explanation, regions = parse_analysis(result.content)
        row.status = "succeeded"
        row.explanation = explanation
        row.regions_json = json.dumps(regions, ensure_ascii=False)
        row.raw_response_json = json.dumps(result.raw_response, ensure_ascii=False)[:100_000]
        row.model_name = result.model
        session.commit()
        session.refresh(row)
        return _payload(row, cached=False)
    except Exception as exc:
        row.status = "failed"
        row.error_message = str(exc)[:500]
        session.commit()
        raise RuntimeError(row.error_message) from exc