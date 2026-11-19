"""Export the backup grocery detector: an open-vocabulary YOLO told the foods the app knows.

    python grocery_detector/export_backup.py                              # YOLOE-26 small
    python grocery_detector/export_backup.py --weights yoloe-11s-seg.pt   # YOLOE-11
    python grocery_detector/export_backup.py --weights yolov8s-worldv2.pt # YOLO-World

The main detector (export_web.py) only finds the classes it was trained on. This one is given the
food names below as text and finds them without any training, so it covers foods the main model
wasn't trained on yet, at lower accuracy. The web app uses it when the main model isn't set up,
and for a photo the main model found nothing in (web/src/lib/detector.js).

Writes web/public/models/grocery-backup.onnx and grocery-backup.labels.json (the app's labels, by
index, then the decoys). Both are gitignored like other weights, so each developer exports once. Ultralytics
downloads the checkpoint (and, for YOLOE, a text encoder) the first time. Restart `npm run dev`
after exporting.

Both output layouts work in the app (web/src/lib/yolo.js): YOLOE-26's end-to-end
[1, 300, 6 + mask numbers], and the raw [1, 4 + classes (+ mask numbers), 8400] of YOLOE-11 and
YOLO-World, which the app filters for duplicates itself.
"""

import argparse
import json
import shutil
from pathlib import Path

from export_web import OUT_DIR, output_shape

# App label -> what to ask the model for. Every label must be in LABELS in
# api/app/services/haul.py and FOOD_LABELS in web/src/data/haulFoods.js, or the app drops it.
# Plain, visual wording works best: "raw meat in a plastic tray", not "meat_tray".
PROMPTS: dict[str, str] = {
    "apple": "apple",
    "banana": "banana",
    "orange": "orange",
    "broccoli": "broccoli",
    "carrot": "carrot",
    "tomato": "tomato",
    "onion": "onion",
    "potato": "potato",
    "lettuce": "head of lettuce",
    "meat_tray": "raw meat in a plastic tray",
    "bell_pepper": "bell pepper",
    "chili_pepper": "chili pepper",
    "cucumber": "cucumber",
    "corn": "corn on the cob",
    "cabbage": "cabbage",
    "cauliflower": "cauliflower",
    "eggplant": "eggplant",
    "zucchini": "zucchini",
    "garlic": "garlic bulb",
    "ginger": "ginger root",
    "spinach": "spinach leaves",
    "mushroom": "mushroom",
    "sweet_potato": "sweet potato",
    "radish": "radish",
    "beet": "beetroot",
    "turnip": "turnip",
    "okra": "okra",
    "pea": "pea pods",
    "pumpkin": "pumpkin",
    "leek": "leek",
    "lemon": "lemon",
    "lime": "lime",
    "grapefruit": "grapefruit",
    "kiwi": "kiwi fruit",
    "mango": "mango",
    "pear": "pear",
    "peach": "peach",
    "nectarine": "nectarine",
    "plum": "plum",
    "avocado": "avocado",
    "pineapple": "pineapple",
    "watermelon": "watermelon",
    "melon": "cantaloupe melon",
    "grape": "bunch of grapes",
    "pomegranate": "pomegranate",
    "papaya": "papaya",
    "passion_fruit": "passion fruit",
    "strawberry": "strawberry",
    "eggs": "carton of eggs",
    "milk": "milk jug",
    "bread": "loaf of bread",
    "cheese": "block of cheese",
    "yogurt": "yogurt container",
    "celery": "celery",
}

# Foods the app doesn't stock, asked for too so they don't get the nearest pantry name (a coconut
# called "sweet potato"). The web app drops them: their labels ("decoy:coconut") aren't in
# FOOD_LABELS. web/src/lib/yolo.js keeps one name per object, so a decoy can win an object.
DECOYS: list[str] = [
    "coconut",
    "dragon fruit",
    "star fruit",
    "kiwano horned melon",
    "rambutan",
    "lychee",
    "longan",
    "snake fruit",
    "persimmon",
    "fig",
    "jackfruit",
    "durian",
    "cherries",
    "blueberries",
    "raspberries",
    "tangerine",
    "bottle",
    "can",
    "box",
    "bag",
]

END_TO_END_MIN_FIELDS = 6  # x1, y1, x2, y2, score, class (+ mask numbers): FIELDS in yolo.js


def load(weights: str, prompts: list[str]):
    """The model, told to look for `prompts` (class i is prompts[i])."""
    if "world" in Path(weights).name.lower():
        from ultralytics import YOLOWorld

        model = YOLOWorld(weights)
        model.set_classes(prompts)
    else:
        from ultralytics import YOLOE

        model = YOLOE(weights)
        model.set_classes(prompts, model.get_text_pe(prompts))
    return model


def readable(shape: list[int], classes: int) -> bool:
    """An output layout web/src/lib/yolo.js can decode."""
    if len(shape) != 3:
        return False
    _, a, b = shape
    raw = a >= 4 + classes and b > a
    end_to_end = b >= END_TO_END_MIN_FIELDS and 0 < a <= 300
    return raw or end_to_end


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--weights",
        default="yoloe-26s-seg.pt",
        help="YOLOE or YOLO-World checkpoint (Ultralytics downloads it)",
    )
    parser.add_argument("--imgsz", type=int, default=640, help="must match INPUT_SIZE in yolo.js")
    args = parser.parse_args()

    labels = [*PROMPTS, *(f"decoy:{name}" for name in DECOYS)]
    model = load(args.weights, [*PROMPTS.values(), *DECOYS])
    # nms=False keeps YOLOE-26's end-to-end head. Older models ignore it and give the raw output.
    onnx_path = Path(
        model.export(format="onnx", imgsz=args.imgsz, dynamic=False, simplify=True, nms=False)
    )

    shape = output_shape(onnx_path)
    if not readable(shape, len(labels)):
        raise SystemExit(f"{args.weights} exported with output {shape}, which the app can't read.")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy(onnx_path, OUT_DIR / "grocery-backup.onnx")
    (OUT_DIR / "grocery-backup.labels.json").write_text(json.dumps(labels), encoding="utf-8")
    print(
        f"Wrote {OUT_DIR / 'grocery-backup.onnx'} ({len(PROMPTS)} foods + {len(DECOYS)} decoys, "
        f"output {shape}, "
        f"{(OUT_DIR / 'grocery-backup.onnx').stat().st_size / 1e6:.0f} MB)"
    )


if __name__ == "__main__":
    main()
