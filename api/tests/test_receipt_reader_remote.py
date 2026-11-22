"""Reading receipts on the receipt reader Space (RECEIPT_READER_URL) instead of in the API."""

import io
from datetime import date

import httpx
import pytest
from PIL import Image

from app.config import Settings
from app.services import receipt_reader
from app.services.receipt_reader import ReadLine, RemoteReaderError

SPACE = "https://team-receipt-reader.hf.space"

SPACE_ANSWER = {
    "menu": [
        {"nm": "TOMATO 057836021900", "price": "1.97", "cnt": "0.896 kg", "unitprice": "2.20"},
        {"nm": "MILK 2L 068700011006", "price": "5.49"},
    ],
    "date": "2026-11-20",
    "items_sold": 2,
}


def photo(width: int = 400, height: int = 1200) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(out, format="JPEG")
    return out.getvalue()


class FakeResponse:
    def __init__(self, status: int, body=None):
        self.status_code = status
        self.body = body

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


@pytest.fixture
def space(monkeypatch: pytest.MonkeyPatch):
    """Point the reader at a fake Space; answers are queued in `replies`, requests recorded."""
    settings = Settings(receipt_reader_url=SPACE + "/", receipt_reader_token="shh")
    monkeypatch.setattr(receipt_reader, "get_settings", lambda: settings)
    monkeypatch.setattr(receipt_reader.time, "sleep", lambda _seconds: None)
    calls: list[dict] = []
    replies: list = []

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        reply = replies.pop(0) if replies else FakeResponse(200, SPACE_ANSWER)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(receipt_reader.httpx, "post", fake_post)
    return calls, replies


def test_reads_on_the_space_and_parses_like_a_local_read(space):
    calls, _ = space
    read = receipt_reader.read_lines(photo())

    assert read.lines == [
        ReadLine("TOMATO", "057836021900", "1.97", "0.896 kg", "2.20"),
        ReadLine("MILK 2L", "068700011006", "5.49"),
    ]
    assert read.purchased_on == date(2026, 11, 20)
    assert read.items_sold == 2
    [call] = calls
    assert call["url"] == f"{SPACE}/read"
    assert call["headers"] == {"X-Reader-Token": "shh"}
    name, data, kind = call["files"]["image"]
    assert kind == "image/jpeg" and data.startswith(b"\xff\xd8")


def test_sends_the_cropped_photo(space):
    calls, _ = space
    corners = [(0.25, 0.0), (0.75, 0.0), (0.75, 0.5), (0.25, 0.5)]
    receipt_reader.read_lines(photo(400, 1200), corners)

    with Image.open(io.BytesIO(calls[0]["files"]["image"][1])) as sent:
        assert sent.size == (200, 600)


def test_shrinks_a_huge_photo_before_sending(space):
    calls, _ = space
    receipt_reader.read_lines(photo(1000, 6000))

    with Image.open(io.BytesIO(calls[0]["files"]["image"][1])) as sent:
        assert max(sent.size) == receipt_reader.REMOTE_MAX_SIDE


def test_waits_for_a_sleeping_space_to_wake(space):
    calls, replies = space
    replies += [FakeResponse(503), httpx.ConnectError("waking"), FakeResponse(503)]

    assert receipt_reader.read_lines(photo()).items_sold == 2
    assert len(calls) == 4


def test_gives_up_when_the_space_never_wakes(space, monkeypatch):
    _, replies = space
    monkeypatch.setattr(receipt_reader, "REMOTE_WAKE_WINDOW", 0.0)
    replies.append(FakeResponse(503))

    with pytest.raises(RemoteReaderError, match="still starting"):
        receipt_reader.read_lines(photo())


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (FakeResponse(401), "refused RECEIPT_READER_TOKEN"),
        (FakeResponse(500), "failed"),
        (FakeResponse(200, {"oops": True}), "unreadable"),
        (FakeResponse(200), "unreadable"),
    ],
)
def test_a_failed_read_says_why(space, reply, message):
    _, replies = space
    replies.append(reply)

    with pytest.raises(RemoteReaderError, match=message):
        receipt_reader.read_lines(photo())


def test_without_a_url_it_reads_locally(monkeypatch):
    monkeypatch.setattr(receipt_reader, "get_settings", lambda: Settings(receipt_reader_url=""))
    monkeypatch.setattr(receipt_reader.httpx, "post", lambda *a, **k: pytest.fail("used Space"))

    class Module:
        @staticmethod
        def read_auto(*_args):
            return SPACE_ANSWER

    monkeypatch.setattr(receipt_reader, "_load", lambda: (Module, (None, None, "cpu", "<s>")))
    assert receipt_reader.read_lines(photo()).items_sold == 2


def test_a_space_url_makes_the_reader_available(monkeypatch):
    # conftest turns available() off for every test; this checks the real one.
    monkeypatch.undo()
    settings = Settings(receipt_reader_url=SPACE)
    monkeypatch.setattr(receipt_reader, "get_settings", lambda: settings)
    assert receipt_reader.available() is True
