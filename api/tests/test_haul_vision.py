"""POST /hauls/identify: Gemini looks at a haul photo the in-browser detector found nothing in."""

import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel
from PIL import Image

from app.main import app
from app.services import haul_vision

client = TestClient(app)


def photo(width: int = 2000, height: int = 1500) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "green").save(out, format="JPEG")
    return out.getvalue()


def post(data: bytes | None = None):
    return client.post(
        "/hauls/identify", files={"image": ("haul.jpg", data or photo(), "image/jpeg")}
    )


class Recorder:
    """The messages sent to the scripted Gemini."""

    sent: list


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch):
    """Answer with the replies queued in the returned list; the sent messages are recorded."""
    replies: list[str] = []
    record = Recorder()
    record.sent = []

    def model():
        fake = FakeListChatModel(responses=list(replies))
        original = fake.invoke

        def invoke(messages, *args, **kwargs):
            record.sent.append(messages)
            return original(messages, *args, **kwargs)

        object.__setattr__(fake, "invoke", invoke)
        return fake

    monkeypatch.setattr(haul_vision, "_vision_model", model)
    return replies, record


def test_turns_gemini_boxes_into_detections(gemini):
    replies, _ = gemini
    replies.append(
        json.dumps(
            {
                "items": [
                    {"label": "apple", "box_2d": [100, 200, 300, 500]},
                    {"label": "Bell Pepper", "box_2d": [0, 0, 1000, 250]},
                    {"label": "dining table", "box_2d": [0, 0, 900, 900]},  # not a food we stock
                    {"label": "banana", "box_2d": [10, 10, 10, 10]},  # a point, not a box
                    {"label": "carrot"},  # no box
                ]
            }
        )
    )

    res = post()

    assert res.status_code == 200
    assert res.json()["detections"] == [
        {
            "id": "g1",
            "label": "apple",
            "confidence": haul_vision.CONFIDENCE,
            "box": {"x": 0.2, "y": 0.1, "w": 0.3, "h": 0.2},
        },
        {
            "id": "g2",
            "label": "bell_pepper",
            "confidence": haul_vision.CONFIDENCE,
            "box": {"x": 0.0, "y": 0.0, "w": 0.25, "h": 1.0},
        },
    ]


def test_sends_a_small_photo_without_metadata(gemini):
    replies, model = gemini
    replies.append('{"items": []}')

    assert post(photo(4000, 3000)).json() == {"detections": []}

    # Nothing found, so it was asked twice, with the same photo.
    assert len(model.sent) == haul_vision.ASKS
    [message] = model.sent[0]
    text, image = message.content
    assert "meat_tray" in text["text"]  # the app's labels are listed
    jpeg = image["image_url"].removeprefix("data:image/jpeg;base64,")
    with Image.open(io.BytesIO(base64.b64decode(jpeg))) as sent:
        assert max(sent.size) == haul_vision.MAX_SIDE
        assert not sent.getexif()


def test_an_empty_answer_is_asked_once_more(gemini):
    replies, model = gemini
    replies += [
        '{"items": []}',
        '{"items": [{"label": "watermelon", "box_2d": [241, 222, 693, 831]}]}',
    ]

    [found] = post().json()["detections"]

    assert found["label"] == "watermelon"
    assert len(model.sent) == 2


def test_an_unreadable_reply_counts_as_nothing_found(gemini):
    replies, _ = gemini
    replies.append("I see some apples!")

    res = post()

    assert res.status_code == 200
    assert res.json() == {"detections": []}


def test_without_a_gemini_key_it_is_unavailable(monkeypatch):
    monkeypatch.setattr(
        haul_vision,
        "_vision_model",
        lambda: (_ for _ in ()).throw(haul_vision.VisionUnavailable("no key")),
    )
    assert post().status_code == 503


def test_a_failed_gemini_call_is_a_503(monkeypatch):
    class Broken:
        def invoke(self, _messages):
            raise TimeoutError("quota")

    monkeypatch.setattr(haul_vision, "_vision_model", lambda: Broken())
    assert post().status_code == 503


def test_something_that_isnt_a_photo_is_refused(gemini):
    assert post(b"not a photo").status_code == 415


def test_needs_a_signed_in_user():
    from tests.conftest import sign_out

    sign_out()
    assert post().status_code in (401, 503)


def test_real_key_settings_build_a_gemini_model(monkeypatch):
    # conftest refuses _vision_model in every test; this checks the key gate on the real one.
    monkeypatch.undo()
    from app.config import Settings

    monkeypatch.setattr(haul_vision, "get_settings", lambda: Settings(gemini_api_key=""))
    with pytest.raises(haul_vision.VisionUnavailable):
        haul_vision._vision_model()
    local = Settings(gemini_api_key="k", llm_local_only=True)
    monkeypatch.setattr(haul_vision, "get_settings", lambda: local)
    with pytest.raises(haul_vision.VisionUnavailable):
        haul_vision._vision_model()
