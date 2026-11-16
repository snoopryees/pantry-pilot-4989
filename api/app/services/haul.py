"""Haul photos: what the grocery detector found -> loose items (produce, weighed meat).

The detector runs in the browser (web/src/lib/detector.js), so the photo never leaves the phone.
The web app sends only the labels it found, and this turns them into pantry names, storage and
FoodKeeper best-before estimates.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.models import Storage
from app.services.foodkeeper import estimate_best_before

# Detector label -> (pantry name, where it's kept). Covers the COCO food classes the pretrained
# model knows and the classes in ml/grocery_detector/data.yaml. Labels not listed here (people,
# tables, cups) are ignored. Keep the keys in sync with web/src/data/haulFoods.js.
LABELS: dict[str, tuple[str, Storage]] = {
    "apple": ("Apples", "fridge"),
    "banana": ("Bananas", "pantry"),
    "orange": ("Oranges", "fridge"),
    "broccoli": ("Broccoli", "fridge"),
    "carrot": ("Carrots", "fridge"),
    "tomato": ("Tomatoes", "pantry"),
    "onion": ("Onions", "pantry"),
    "potato": ("Potatoes", "pantry"),
    "lettuce": ("Lettuce", "fridge"),
    "meat_tray": ("Fresh meat", "fridge"),
}


@dataclass(frozen=True)
class Found:
    """One detection, as the web app reports it."""

    id: str
    label: str
    confidence: float


@dataclass(frozen=True)
class GroupedItem:
    """Every detection of one food, as one pantry item."""

    name: str
    storage: Storage
    best_before: date
    confidence: float
    count: int
    detection_ids: list[str]


def group_detections(detections: Iterable[Found], today: date) -> list[GroupedItem]:
    """One pantry item per food, most confident first, with a FoodKeeper best-before estimate."""
    groups: dict[str, list[Found]] = {}
    for detection in detections:
        if detection.label in LABELS:
            groups.setdefault(detection.label, []).append(detection)

    items = []
    for label, members in groups.items():
        name, storage = LABELS[label]
        items.append(
            GroupedItem(
                name=name,
                storage=storage,
                best_before=estimate_best_before(today, storage, name=name),
                confidence=max(d.confidence for d in members),
                count=len(members),
                detection_ids=[d.id for d in members],
            )
        )
    return sorted(items, key=lambda item: -item.confidence)
