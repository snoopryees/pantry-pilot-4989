import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.config import Settings
from app.db import TrainingPhotoRow
from app.export_training import class_ids, export, forget_sent, yolo_lines
from app.main import app
from app.routers import training
from app.services import roboflow
from app.services.haul import LABELS
from tests.conftest import sign_in_as

client = TestClient(app)


def jpeg(width: int = 2000, height: int = 1500, exif: bool = False) -> bytes:
    out = io.BytesIO()
    image = Image.new("RGB", (width, height), "green")
    if exif:
        info = Image.Exif()
        info[0x010F] = "PhoneMaker"  # Make
        image.save(out, format="JPEG", exif=info)
    else:
        image.save(out, format="JPEG")
    return out.getvalue()


def box(label: str, x=0.1, y=0.2, w=0.3, h=0.4) -> dict:
    return {"label": label, "x": x, "y": y, "w": w, "h": h}


def upload(labels: list[dict], detected: list[dict] | None = None, data: bytes | None = None):
    form = {"labels": json.dumps(labels)}
    if detected is not None:
        form["detected"] = json.dumps(detected)
    files = {"image": ("haul.jpg", data or jpeg(), "image/jpeg")}
    return client.post("/training/photos", data=form, files=files)


def stored(session_factory) -> list[TrainingPhotoRow]:
    with session_factory() as session:
        return list(session.scalars(select(TrainingPhotoRow)))


def test_sharing_is_on_until_turned_off():
    assert client.get("/training/settings").json() == {"share": True, "photoCount": 0}

    res = client.put("/training/settings", json={"share": False})
    assert res.json()["share"] is False
    assert client.get("/training/settings").json()["share"] is False

    client.put("/training/settings", json={"share": True})
    assert client.get("/training/settings").json()["share"] is True


def test_saves_the_photo_with_fixed_and_original_boxes(session_factory):
    res = upload([box("lemon")], detected=[box("orange")])
    assert res.status_code == 201

    [row] = stored(session_factory)
    assert row.labels == [box("lemon")]
    assert row.detected == [box("orange")]
    assert client.get("/training/settings").json()["photoCount"] == 1


def test_photo_is_shrunk_and_loses_its_metadata(session_factory):
    upload([], data=jpeg(4000, 3000, exif=True))

    [row] = stored(session_factory)
    assert (row.width, row.height) == (1280, 960)
    with Image.open(io.BytesIO(row.image)) as image:
        assert image.size == (1280, 960)
        assert not image.getexif()


def test_a_photo_with_no_food_is_still_kept(session_factory):
    assert upload([]).status_code == 201
    assert stored(session_factory)[0].labels == []


def test_refused_while_sharing_is_off(session_factory):
    client.put("/training/settings", json={"share": False})
    assert upload([box("apple")]).status_code == 403
    assert stored(session_factory) == []


@pytest.mark.parametrize(
    "labels",
    [
        [box("dining table")],  # not a food the app knows
        [box("apple", x=1.5)],  # off the photo
        [box("apple", w=0)],  # no size
        "not a list",
    ],
)
def test_bad_boxes_are_refused(labels, session_factory):
    form = {"labels": labels if isinstance(labels, str) else json.dumps(labels)}
    files = {"image": ("haul.jpg", jpeg(), "image/jpeg")}
    assert client.post("/training/photos", data=form, files=files).status_code == 422
    assert stored(session_factory) == []


def test_not_a_photo_is_refused():
    files = {"image": ("haul.jpg", b"not an image", "image/jpeg")}
    res = client.post("/training/photos", data={"labels": "[]"}, files=files)
    assert res.status_code == 415


def test_delete_removes_only_your_own_photos(session_factory):
    upload([box("apple")])
    sign_in_as("someone-else")
    upload([box("pear")])

    res = client.delete("/training/photos")
    assert res.json()["photoCount"] == 0
    [left] = stored(session_factory)
    assert left.labels == [box("apple")]


def test_every_food_the_app_knows_has_a_training_class():
    """The app labels boxes with LABELS; the export numbers them from data.yaml."""
    assert set(LABELS) <= set(class_ids())


def test_yolo_lines_are_centre_and_size():
    lines, missing = yolo_lines([box("apple"), box("dragon fruit")], {"apple": 0})
    assert lines == ["0 0.250000 0.400000 0.300000 0.400000"]
    assert missing == {"dragon fruit"}


def test_export_writes_images_and_labels_once(tmp_path, session_factory):
    upload([box("banana")])
    upload([])
    ids = class_ids()

    with session_factory() as session:
        assert export(tmp_path, ids, session) == (2, 0, set())
        assert export(tmp_path, ids, session) == (0, 2, set())

    labels = sorted(p.read_text() for p in (tmp_path / "labels").iterdir())
    assert labels == ["", f"{ids['banana']} 0.250000 0.400000 0.300000 0.400000\n"]
    assert len(list((tmp_path / "images").iterdir())) == 2
    assert class_ids(tmp_path / "data.yaml") == ids  # same numbers as ml/'s data.yaml


class FakeResponse:
    def __init__(self, body: dict, status: int = 200):
        self.body, self.status_code, self.text = body, status, str(body)

    def json(self) -> dict:
        return self.body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("POST", "https://api.roboflow.com")
            raise httpx.HTTPStatusError("bad", request=request, response=None)


@pytest.fixture
def roboflow_on(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Set a Roboflow key and record the requests instead of sending them."""
    settings = Settings(roboflow_api_key="test-key", roboflow_project="groceries")
    monkeypatch.setattr(training, "get_settings", lambda: settings)
    calls: list[tuple[str, dict]] = []

    def fake_post(url: str, **kwargs) -> FakeResponse:
        calls.append((url, kwargs))
        return FakeResponse({"success": True, "id": "rf-1"})

    monkeypatch.setattr(roboflow.httpx, "post", fake_post)
    return calls


def test_without_a_key_nothing_goes_to_roboflow(session_factory, monkeypatch):
    monkeypatch.setattr(roboflow.httpx, "post", lambda *a, **k: pytest.fail("sent to Roboflow"))
    upload([box("apple")])
    assert stored(session_factory)[0].roboflow_id is None


def test_with_a_key_the_photo_and_its_boxes_go_to_roboflow(session_factory, roboflow_on):
    upload([box("banana")])

    [row] = stored(session_factory)
    assert row.roboflow_id == "rf-1"
    (image_url, image), (label_url, label) = roboflow_on
    assert image_url == "https://api.roboflow.com/dataset/groceries/upload"
    assert image["params"]["tag"] == "app"
    assert image["files"]["file"][1].startswith(b"\xff\xd8")  # the JPEG the API made
    assert label_url == "https://api.roboflow.com/dataset/groceries/annotate/rf-1"
    ids = class_ids()
    assert label["json"]["annotationFile"] == f"{ids['banana']} 0.250000 0.400000 0.300000 0.400000"
    assert label["json"]["labelmap"][str(ids["banana"])] == "banana"


def test_a_photo_with_no_boxes_is_sent_without_labels(session_factory, roboflow_on):
    upload([])
    assert len(roboflow_on) == 1  # the image only


def test_a_roboflow_failure_keeps_the_photo(session_factory, roboflow_on, monkeypatch):
    monkeypatch.setattr(roboflow.httpx, "post", lambda *a, **k: FakeResponse({}, status=401))
    assert upload([box("apple")]).status_code == 201
    [row] = stored(session_factory)
    assert row.roboflow_id is None


def test_after_roboflow_has_it_only_the_boxes_stay(session_factory, roboflow_on):
    upload([box("banana")])

    [row] = stored(session_factory)
    assert row.image is None
    assert row.sent_at is not None
    assert row.labels == [box("banana")]


def test_forget_sent_drops_only_exported_photos(tmp_path, session_factory):
    upload([box("banana")])
    with session_factory() as session:
        export(tmp_path, class_ids(), session)
    upload([box("pear")])  # came in after the export, so not uploaded yet

    with session_factory() as session:
        assert forget_sent(tmp_path, session) == 1
        assert forget_sent(tmp_path, session) == 0

    kept = {row.labels[0]["label"]: row.image for row in stored(session_factory)}
    assert kept["banana"] is None
    assert kept["pear"] is not None


def test_export_skips_photos_already_sent(tmp_path, session_factory):
    upload([box("banana")])
    with session_factory() as session:
        export(tmp_path / "first", class_ids(), session)
        forget_sent(tmp_path / "first", session)
        assert export(tmp_path / "second", class_ids(), session) == (0, 0, set())
