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
    "bell_pepper": ("Bell peppers", "fridge"),
    "chili_pepper": ("Chili peppers", "fridge"),
    "cucumber": ("Cucumbers", "fridge"),
    "corn": ("Corn on the cob", "fridge"),
    "cabbage": ("Cabbage", "fridge"),
    "cauliflower": ("Cauliflower", "fridge"),
    "eggplant": ("Eggplant", "fridge"),
    "zucchini": ("Zucchini", "fridge"),
    "garlic": ("Garlic", "pantry"),
    "ginger": ("Ginger root", "fridge"),
    "spinach": ("Spinach", "fridge"),
    "mushroom": ("Mushrooms", "fridge"),
    "sweet_potato": ("Sweet potatoes", "pantry"),
    "radish": ("Radishes", "fridge"),
    "beet": ("Beets", "fridge"),
    "turnip": ("Turnips", "fridge"),
    "okra": ("Okra", "fridge"),
    "pea": ("Peas", "fridge"),
    "pumpkin": ("Pumpkin", "pantry"),
    "leek": ("Leeks", "fridge"),
    "lemon": ("Lemons", "fridge"),
    "lime": ("Limes", "fridge"),
    "grapefruit": ("Grapefruit", "fridge"),
    "kiwi": ("Kiwi fruit", "fridge"),
    "mango": ("Mangoes", "pantry"),
    "pear": ("Pears", "fridge"),
    "peach": ("Peaches", "fridge"),
    "nectarine": ("Nectarines", "fridge"),
    "plum": ("Plums", "fridge"),
    "avocado": ("Avocados", "pantry"),
    # FoodKeeper's counter times for these are for cut fruit (1 day); whole keeps in the fridge.
    "pineapple": ("Pineapple", "fridge"),
    "watermelon": ("Watermelon", "fridge"),
    "melon": ("Melons", "pantry"),
    "grape": ("Grapes", "fridge"),
    "pomegranate": ("Pomegranates", "fridge"),
    "papaya": ("Papaya", "pantry"),
    "passion_fruit": ("Passionfruit", "fridge"),
    "strawberry": ("Strawberries", "fridge"),
    # Only the open-vocabulary backup detector finds these (ml/grocery_detector/export_backup.py).
    "eggs": ("Eggs", "fridge"),
    "milk": ("Milk", "fridge"),
    "bread": ("Bread", "pantry"),
    "cheese": ("Cheese", "fridge"),
    "yogurt": ("Yogurt", "fridge"),
    "celery": ("Celery", "fridge"),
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
