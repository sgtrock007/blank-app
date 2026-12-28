import base64
import io
import json

import anthropic
import pytest
from PIL import Image

from fitness import food_photo


def photo(size=(3000, 2000)):
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    out = io.BytesIO()
    Image.new("RGB", size, "green").save(out, "JPEG", exif=exif)
    return out.getvalue()


def test_prepare_shrinks_and_strips_metadata():
    image = Image.open(io.BytesIO(base64.b64decode(food_photo.prepare(photo()))))
    assert max(image.size) == food_photo.MAX_SIDE
    assert not image.getexif()


def test_prepare_rejects_other_files():
    with pytest.raises(food_photo.PhotoError):
        food_photo.prepare(b"not a photo")


@pytest.fixture
def api(monkeypatch):
    """Answers the SDK's HTTP requests, so the real request building and parsing run."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    seen = {}
    http = anthropic.DefaultHttpxClient.__mro__[1].__module__.split(".")[0]
    httpx = __import__(http)
    real = anthropic.Anthropic

    def handle(request):
        seen["body"], seen["headers"] = json.loads(request.content), request.headers
        return httpx.Response(seen.get("status", 200), json=seen["reply"])

    monkeypatch.setattr(
        food_photo.anthropic, "Anthropic",
        lambda **kw: real(**{**kw, "max_retries": 0}, http_client=httpx.Client(transport=httpx.MockTransport(handle))),
    )
    return seen


def reply(text, stop="end_turn"):
    return {
        "id": "msg_1", "type": "message", "role": "assistant", "model": food_photo.MODEL, "stop_reason": stop,
        "stop_sequence": None, "content": [{"type": "text", "text": text}] if text else [],
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


ITEM = {"name": "Rice", "grams": 150, "kcal": 195, "protein": 4, "carbs": 42, "fat": -1, "fiber": 0.6}


def test_estimate(api):
    api["reply"] = reply(json.dumps({"items": [ITEM], "confidence": "high", "assumptions": "None."}))
    result = food_photo.estimate(photo(), "a cup of rice")
    assert (result.items[0].kcal, result.items[0].fat) == (195, 0)
    content = api["body"]["messages"][0]["content"]
    assert content[0]["type"] == "image" and "a cup of rice" in content[1]["text"]
    assert api["body"]["output_config"]["format"]["type"] == "json_schema"
    assert api["body"]["fallbacks"] == "default"


@pytest.mark.parametrize("bad", [reply(None, "refusal"), reply('{"items": [', "max_tokens"), reply("{}", "schema_enforcement_failed")])
def test_unusable_answers(api, bad):
    api["reply"] = bad
    with pytest.raises(food_photo.PhotoError):
        food_photo.estimate(photo())


def test_bad_key(api):
    api.update(status=401, reply={"type": "error", "error": {"type": "authentication_error", "message": "no"}})
    with pytest.raises(food_photo.PhotoError, match="ANTHROPIC_API_KEY"):
        food_photo.estimate(photo())
