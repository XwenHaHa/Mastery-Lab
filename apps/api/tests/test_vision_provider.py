import asyncio
import base64
import json

import httpx
import pytest

from app.services.vision import OpenAICompatibleVisionProvider, validate_regions


def test_vision_provider_sends_original_image_as_data_url():
    asyncio.run(_test_vision_provider_sends_original_image_as_data_url())


async def _test_vision_provider_sends_original_image_as_data_url():
    image = b"\x89PNG\r\n\x1a\nimage-data"
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"model": "vision-v1", "choices": [{"message": {"content": "A flow chart."}}]})

    provider = OpenAICompatibleVisionProvider(transport=httpx.MockTransport(handler))
    result = await provider.analyze_image(base_url="https://api.example/v1", model_name="vision-v1", api_key="secret-key", image=image, mime_type="image/png", prompt="Explain the diagram")

    assert result.content == "A flow chart."
    assert requests[0].url.path == "/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer secret-key"
    body = json.loads(requests[0].content)
    image_part = body["messages"][0]["content"][1]
    assert image_part["type"] == "image_url"
    assert image_part["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(image).decode("ascii")


def test_vision_provider_rejects_unsupported_vision_without_text_fallback():
    asyncio.run(_test_vision_provider_rejects_unsupported_vision_without_text_fallback())


async def _test_vision_provider_rejects_unsupported_vision_without_text_fallback():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "image input unsupported"}})

    provider = OpenAICompatibleVisionProvider(transport=httpx.MockTransport(handler))
    with pytest.raises(RuntimeError) as error:
        await provider.analyze_image(base_url="https://api.example/v1", model_name="text-only", api_key="secret-key", image=b"image", mime_type="image/jpeg", prompt="Describe")
    assert "secret-key" not in str(error.value)


def test_regions_accept_only_normalized_positive_boxes():
    expected = {"label": "node", "x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}
    assert validate_regions([expected]) == [expected]
    assert validate_regions([
        {"label": "bad", "x": 0.9, "y": 0.2, "width": 0.3, "height": 0.4},
        {"label": "zero", "x": 0.1, "y": 0.2, "width": 0, "height": 0.4},
    ]) == []