import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.foodkeeper import lookup_shelf_life
from app.services.haul import LABELS, Found, group_detections

client = TestClient(app)

WEB_FOODS = Path(__file__).resolve().parents[2] / "web" / "src" / "data" / "haulFoods.js"


def detection(id: str, label: str, confidence: float) -> dict:
    return {"id": id, "label": label, "confidence": confidence}


def test_groups_detections_into_pantry_items():
    res = client.post(
        "/hauls",
        json={
            "detections": [
                detection("d1", "banana", 0.94),
                detection("d2", "tomato", 0.81),
                detection("d3", "tomato", 0.91),
                detection("d4", "dining table", 0.99),  # not food, so left out
            ]
        },
    )

    assert res.status_code == 200
    bananas, tomatoes = res.json()["items"]  # most confident first
    assert bananas["name"] == "Bananas" and bananas["count"] == 1
    assert bananas["detectionIds"] == ["d1"]
    assert tomatoes == {
        "id": "l2",
        "name": "Tomatoes",
        "storage": "pantry",
        "bestBefore": (date.today() + timedelta(days=7)).isoformat(),
        "source": "detector",
        "confidence": 0.91,
        "count": 2,
        "detectionIds": ["d2", "d3"],
    }


def test_nothing_found():
    res = client.post("/hauls", json={"detections": []})
    assert res.json() == {"items": []}


@pytest.mark.parametrize(
    "bad",
    [
        detection("d1", "banana", 1.5),  # confidence is 0 to 1
        detection("", "banana", 0.9),
        detection("d1", "x" * 41, 0.9),
    ],
)
def test_rejects_bad_detections(bad: dict):
    assert client.post("/hauls", json={"detections": [bad]}).status_code == 422


def test_rejects_too_many_detections():
    many = [detection(f"d{i}", "banana", 0.9) for i in range(301)]
    assert client.post("/hauls", json={"detections": many}).status_code == 422


def test_group_ignores_unknown_labels():
    assert group_detections([Found("d1", "person", 0.9)], date.today()) == []


@pytest.mark.parametrize("label", LABELS)
def test_every_label_has_a_foodkeeper_match(label: str):
    """So detected food gets a real best-before estimate, not the per-storage default."""
    name, storage = LABELS[label]
    assert lookup_shelf_life(name, storage, False) is not None


def test_web_app_boxes_the_same_foods():
    """The live camera only boxes foods the API can add, so the two lists must match."""
    web_labels = set(re.findall(r"'([a-z_ ]+)'", WEB_FOODS.read_text(encoding="utf-8")))
    assert web_labels == set(LABELS)


BACKUP_EXPORT = Path(__file__).resolve().parents[2] / "ml" / "grocery_detector" / "export_backup.py"


def test_backup_detector_asks_only_for_foods_the_app_knows():
    """The backup model's labels come from PROMPTS in export_backup.py. A label missing from
    LABELS would be found on the phone and then dropped, so every one must be here too."""
    text = BACKUP_EXPORT.read_text(encoding="utf-8")
    block = text[text.index("PROMPTS: dict[str, str] = {") : text.index("\n}\n")]
    prompts = set(re.findall(r'^\s+"([a-z_]+)": "', block, flags=re.MULTILINE))
    assert prompts == set(LABELS)
