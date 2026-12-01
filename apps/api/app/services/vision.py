from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any

import httpx

from ..core.config import settings


@dataclass(slots=True)
class VisionResult:
    content: str
    model: str
    raw_response: dict[str, Any]


class OpenAICompatibleVisionProvider:
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def analyze_image(
        self, *, base_url: str, model_name: str, api_key: str, image: bytes,
        mime_type: str, prompt: str,
    ) -> VisionResult:
        if mime_type not in {"image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"}:
            raise ValueError("不支持的图片类型")
        endpoint = base_url.strip().rstrip("/")
        if not endpoint.endswith("/chat/completions"):
            endpoint += "/chat/completions"
        payload = {
            "model": model_name,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64.b64encode(image).decode('ascii')}"}},
            ]}],
            "temperature": 0,
            "max_tokens": 1200,
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds, transport=self._transport) as client:
                response = await client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise RuntimeError("视觉模型请求超时，请稍后重试") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"无法连接视觉模型（{exc.__class__.__name__}）") from exc
        if response.status_code >= 400:
            raise RuntimeError(f"视觉模型拒绝图片输入或请求失败（HTTP {response.status_code}），请确认该模型支持视觉输入")
        try:
            raw = response.json()
            choices = raw.get("choices") or []
            content = choices[0].get("message", {}).get("content", "") if choices else ""
        except (ValueError, AttributeError, TypeError, IndexError) as exc:
            raise RuntimeError("视觉模型返回格式无效") from exc
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("视觉模型返回了空内容")
        return VisionResult(content=content.strip(), model=str(raw.get("model") or model_name), raw_response=raw)


def validate_regions(regions: Any) -> list[dict[str, float | str]]:
    if not isinstance(regions, list):
        return []
    valid = []
    for item in regions:
        if not isinstance(item, dict):
            continue
        try:
            x, y = float(item["x"]), float(item["y"])
            width, height = float(item["width"]), float(item["height"])
        except (KeyError, TypeError, ValueError):
            continue
        if not all(0 <= value <= 1 for value in (x, y, width, height)) or width <= 0 or height <= 0 or x + width > 1 or y + height > 1:
            continue
        valid.append({"label": str(item.get("label") or "区域")[:120], "x": x, "y": y, "width": width, "height": height})
    return valid


def parse_analysis(content: str) -> tuple[str, list[dict[str, float | str]]]:
    try:
        payload = json.loads(content)
    except (ValueError, TypeError):
        return content, []
    if not isinstance(payload, dict):
        return content, []
    explanation = payload.get("explanation")
    return (explanation if isinstance(explanation, str) else content), validate_regions(payload.get("regions"))