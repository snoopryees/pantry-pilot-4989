"""Training boxes in YOLO's text format, numbered like ml/grocery_detector/data.yaml. Used by the
export (app/export_training.py) and the Roboflow upload (app/services/roboflow.py)."""

import re
from pathlib import Path

DATA_YAML = Path(__file__).resolve().parents[3] / "ml" / "grocery_detector" / "data.yaml"


def class_ids(data_yaml: Path = DATA_YAML) -> dict[str, int]:
    """data.yaml's `names:` block (lines like "  7: meat_tray") as name -> class number."""
    text = data_yaml.read_text(encoding="utf-8")
    names = text[text.index("names:") :]
    return {name: int(i) for i, name in re.findall(r"^\s+(\d+):\s*(\w+)\s*$", names, re.M)}


def yolo_lines(boxes: list[dict], ids: dict[str, int]) -> tuple[list[str], set[str]]:
    """Boxes (top-left corner and size, 0-1) -> YOLO lines ("class cx cy w h"), plus any labels
    that data.yaml doesn't have, which are left out."""
    lines, missing = [], set()
    for box in boxes:
        if box["label"] not in ids:
            missing.add(box["label"])
            continue
        cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
        lines.append(f"{ids[box['label']]} {cx:.6f} {cy:.6f} {box['w']:.6f} {box['h']:.6f}")
    return lines, missing


def dataset_yaml(ids: dict[str, int]) -> str:
    """A data.yaml for an exported folder, with the same class numbers."""
    names = sorted(ids, key=ids.get)
    lines = ["# Made by python -m app.export_training", "train: images", "val: images", ""]
    lines += [f"nc: {len(names)}", "names:"] + [f"  {ids[name]}: {name}" for name in names]
    return "\n".join(lines) + "\n"
