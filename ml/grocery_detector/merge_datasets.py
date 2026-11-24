"""Merge several YOLO datasets (Roboflow Universe exports, our own haul photos) into one.

    python grocery_detector/merge_datasets.py --inspect   # list every source's classes only
    python grocery_detector/merge_datasets.py             # rebuild ml/data/grocery/

Every folder in ml/data/sources/ with a data.yaml is a source: download_datasets.py puts the
Universe datasets there, and our own labelled haul photos go there too (export them from Roboflow
or Label Studio in YOLO format). Each source numbers its classes its own way, so this:

1. Renames every source class onto the `names:` in data.yaml ("Tomatoes", "tomato_red" ->
   tomato), using SYNONYMS and simple plurals. Non-food classes in DROP lose their boxes.
2. Skips whole images that contain a class it doesn't know. Keeping them without that box would
   teach the model that the food is background. --inspect lists these classes: add each one to
   data.yaml (to learn it), SYNONYMS (if it's another name for one we have) or DROP (not food).
3. Turns polygon labels (segmentation exports) into boxes.
4. Drops exact duplicate photos, which Universe datasets often share.
5. Splits everything 70/20/10 into train/val/test by a hash of each photo, ignoring the sources'
   own splits, so the same photo can never be in both train and val.
6. Holds out our own real haul photos: the Test split of each source in HOLDOUT_SOURCES goes to
   haul_test instead, which training never sees, with haul_test.yaml to score a model on it:
       yolo val model=<best.pt> data=data/grocery/haul_test.yaml
   The other split scores only show how well the model does on photos like the datasets'; this
   one shows how it does on photos like the app's. A copy of a held-out photo in another source
   is dropped, so it can't leak into training.

The output (ml/data/grocery/images|labels/train|val|test|haul_test) is rebuilt from scratch on
every run.
"""

import argparse
import hashlib
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ML_DIR = Path(__file__).resolve().parents[1]
SOURCES_DIR = ML_DIR / "data" / "sources"
DATA_YAML = Path(__file__).resolve().parent / "data.yaml"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = (("train", 70), ("val", 90), ("test", 100))  # cumulative percent
FEW_BOXES = 150  # warn when a class has fewer boxes than this to learn from

# Our own Roboflow project (OWN_PROJECT in download_datasets.py): its Test split is held out.
HOLDOUT_SOURCES = {"pantry-pilot-grocery-detector"}
HOLDOUT = "haul_test"

# Other names sources use for our classes (after lower-casing and turning spaces/dashes into _).
# Plurals ("tomatoes", "carrots") are handled without listing them.
SYNONYMS = {
    "red_apple": "apple",
    "green_apple": "apple",
    "apple_red": "apple",
    "apple_green": "apple",
    "royal_gala": "apple",
    "pink_lady": "apple",
    "golden_delicious": "apple",
    "granny_smith": "apple",
    "red_delicious": "apple",
    "tomatoe": "tomato",
    "cherry_tomato": "tomato",
    "regular_tomato": "tomato",
    "vine_tomato": "tomato",
    "beef_tomato": "tomato",
    "floury_potato": "potato",
    "solid_potato": "potato",
    "sweetpotato": "sweet_potato",
    "red_onion": "onion",
    "white_onion": "onion",
    "yellow_onion": "onion",
    "romaine": "lettuce",
    "romaine_lettuce": "lettuce",
    "iceberg_lettuce": "lettuce",
    "capsicum": "bell_pepper",
    "pepper": "bell_pepper",
    "green_pepper": "bell_pepper",
    "red_pepper": "bell_pepper",
    "yellow_pepper": "bell_pepper",
    "paprika": "bell_pepper",
    "red_bell_pepper": "bell_pepper",
    "green_bell_pepper": "bell_pepper",
    "yellow_bell_pepper": "bell_pepper",
    "orange_bell_pepper": "bell_pepper",
    "chili": "chili_pepper",
    "chilli": "chili_pepper",
    "chile": "chili_pepper",
    "hot_pepper": "chili_pepper",
    "jalapeno": "chili_pepper",
    "jelapeno": "chili_pepper",  # sic, in vegetables-detection-ryup0
    "raddish": "radish",  # sic, in vegetables-8p9jz
    "beetroot": "beet",
    "red_beet": "beet",
    "pomogranate": "pomegranate",  # sic, in vegetables-8p9jz
    "conference": "pear",  # pear varieties, in grocery-detection-vud86
    "anjou": "pear",
    "kaiser": "pear",
    "satsuma": "orange",
    "red_grapefruit": "grapefruit",
    "kiwifruit": "kiwi",
    "cantaloupe": "melon",
    "galia_melon": "melon",
    "honeydew_melon": "melon",
    "honeydew": "melon",
    "aubergine": "eggplant",
    "brinjal": "eggplant",
    "courgette": "zucchini",
    "maize": "corn",
    "sweetcorn": "corn",
    "ladyfinger": "okra",
    "lady_finger": "okra",
    "bhindi": "okra",
    "mandarin": "orange",
    "tangerine": "orange",
    "clementine": "orange",
    "scallion": "green_onion",
    "spring_onion": "green_onion",
    "meat": "meat_tray",
    "raw_meat": "meat_tray",
    "packaged_meat": "meat_tray",
}

# Classes we don't learn: their boxes are removed and the photo is kept.
DROP = {
    # Not food.
    "person",
    "hand",
    "basket",
    "bag",
    "plastic_bag",
    "box",
    "plate",
    "bowl",
    "table",
    "tray",
    "shelf",
    "price_tag",
    "label",
    "barcode",
    "background",
    # Packaged goods: they have barcodes, so they come in through the receipt instead.
    "milk",
    "juice",
    "egg",
    "spam",
    "slice_cheeze",
    "cereal",
    # Food we can't learn well or estimate: 12k tiny soybean boxes would swamp every other
    # class, FoodKeeper has no figs, gourds or sapodilla, and the rest have under 10 boxes.
    "soy_bean",
    "fig",
    "bittergourd",
    "bottlegourd",
    "scarletgourd",
    "spounggourd",
    "sapodilla",
    "coriander",
    "calabash",
    "bean",
}
# Brand-name packaged products (e.g. "Arla-Standard-Milk" in grocery-detection-vud86).
DROP_PREFIXES = ("arla_", "alpro_", "oatly_", "tropicana_", "bravo_", "god_morgon_", "garant_")


def normalize(name: str) -> str:
    return "_".join(str(name).strip().lower().replace("-", " ").split())


def canonical(name: str, targets: set[str]) -> str | None:
    """The data.yaml class a source class means, or None if we don't know it."""
    n = normalize(name)
    candidates = [n, SYNONYMS.get(n)]
    if n.endswith("ies"):
        candidates.append(n[:-3] + "y")  # cherries -> cherry
    if n.endswith("es"):
        candidates.append(n[:-2])  # tomatoes -> tomato, potatoes -> potato
    if n.endswith("s"):
        candidates.append(n[:-1])  # carrots -> carrot
    for c in candidates:
        if c and c in targets:
            return c
        if c and SYNONYMS.get(c) in targets:
            return SYNONYMS[c]
    return None


def suggest(name: str) -> str:
    """The class name to add to data.yaml for an unknown source class."""
    n = normalize(name)
    if n in SYNONYMS:
        return SYNONYMS[n]
    if n.endswith(("ss", "us")):  # glass, delicious: not plurals
        return n
    for suffix, replacement in (("ies", "y"), ("oes", "o"), ("s", "")):
        if n.endswith(suffix):
            return n[: -len(suffix)] + replacement
    return n


def is_dropped(name: str) -> bool:
    n = normalize(name)
    return n in DROP or n.removesuffix("s") in DROP or n.startswith(DROP_PREFIXES)


def load_names(yaml_path: Path) -> list[str]:
    names = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))["names"]
    if isinstance(names, dict):  # {0: apple, 1: banana}
        return [names[i] for i in sorted(names)]
    return list(names)


def label_path(image: Path) -> Path:
    """YOLO keeps labels next to images, with `images` swapped for `labels` in the path."""
    parts = list(image.parts)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] == "images":
            parts[i] = "labels"
            break
    return Path(*parts).with_suffix(".txt")


def to_box(values: list[float]) -> tuple[float, float, float, float] | None:
    """A YOLO box (cx, cy, w, h) from either a box or a polygon (x1 y1 x2 y2 ...), all 0-1."""
    if len(values) == 4:
        cx, cy, w, h = values
        x1, y1, x2, y2 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    elif len(values) >= 6 and len(values) % 2 == 0:
        xs, ys = values[0::2], values[1::2]
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
    else:
        return None
    x1, y1 = max(x1, 0.0), max(y1, 0.0)
    x2, y2 = min(x2, 1.0), min(y2, 1.0)
    if x2 - x1 < 1e-3 or y2 - y1 < 1e-3:
        return None
    return (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1


def split_for(digest: str) -> str:
    bucket = int(digest[:8], 16) % 100
    return next(name for name, upto in SPLITS if bucket < upto)


@dataclass
class SourceReport:
    name: str
    classes: Counter = field(default_factory=Counter)  # source class -> boxes
    images: int = 0
    kept: int = 0
    duplicates: int = 0
    skipped_unknown: int = 0
    bad_lines: int = 0


def find_sources(sources_dir: Path) -> list[Path]:
    return sorted(p.parent for p in sources_dir.glob("*/data.yaml"))


def read_labels(path: Path, names: list[str], report: SourceReport):
    """[(source class name, box)] for one label file. Missing file = no boxes."""
    found = []
    if not path.exists():
        return found
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if not parts:
            continue
        try:
            cls = int(float(parts[0]))
            box = to_box([float(v) for v in parts[1:]])
        except ValueError:
            box = None
        if box is None or not 0 <= cls < len(names):
            report.bad_lines += 1
            continue
        found.append((names[cls], box))
    return found


def merge(sources_dir: Path, out_dir: Path, data_yaml: Path, write: bool) -> int:
    targets = load_names(data_yaml)
    index = {name: i for i, name in enumerate(targets)}
    sources = find_sources(sources_dir)
    if not sources:
        sys.exit(
            f"No datasets in {sources_dir}. Run grocery_detector/download_datasets.py, or unzip "
            "a YOLO export into its own folder there."
        )

    if write:
        (out_dir / "haul_test.yaml").unlink(missing_ok=True)
        for sub in ("images", "labels"):
            shutil.rmtree(out_dir / sub, ignore_errors=True)
            for split in (*(s for s, _ in SPLITS), HOLDOUT):
                (out_dir / sub / split).mkdir(parents=True, exist_ok=True)

    seen: set[str] = set()
    boxes = defaultdict(Counter)  # split -> target class -> boxes
    images_per_split = Counter()
    unknown = defaultdict(set)  # source class -> sources that have it
    reports = {}

    # Every photo, held-out ones first: a copy of one elsewhere is then the duplicate that's
    # dropped, so a held-out photo can't also be trained on.
    photos = []
    for source in sources:
        reports[source.name] = SourceReport(source.name)
        names = load_names(source / "data.yaml")
        for image in sorted(p for p in source.rglob("*") if p.suffix.lower() in IMAGE_EXTS):
            held_out = source.name in HOLDOUT_SOURCES and is_test_split(image, source)
            photos.append((not held_out, source, names, image))
    photos.sort(key=lambda p: p[0])  # stable: otherwise in source order

    for trained, source, names, image in photos:
        report = reports[source.name]
        report.images += 1
        labels = read_labels(label_path(image), names, report)
        report.classes.update(name for name, _ in labels)

        kept, has_unknown = [], False
        for name, box in labels:
            target = canonical(name, set(index))
            if target is not None:
                kept.append((index[target], box))
            elif not is_dropped(name):
                has_unknown = True
                unknown[name].add(source.name)
        if has_unknown:
            report.skipped_unknown += 1
            continue

        data = image.read_bytes()
        digest = hashlib.sha1(data).hexdigest()
        if digest in seen:
            report.duplicates += 1
            continue
        seen.add(digest)
        report.kept += 1

        split = split_for(digest) if trained else HOLDOUT
        images_per_split[split] += 1
        for cls, _ in kept:
            boxes[split][targets[cls]] += 1
        if write:
            stem = f"{source.name}_{digest[:12]}"
            (out_dir / "images" / split / f"{stem}{image.suffix.lower()}").write_bytes(data)
            lines = [f"{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}" for cls, (cx, cy, w, h) in kept]
            (out_dir / "labels" / split / f"{stem}.txt").write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )

    if write and images_per_split[HOLDOUT]:
        write_holdout_yaml(out_dir, targets)
    print_report(list(reports.values()), targets, boxes, images_per_split, unknown, write, out_dir)
    return 0


def is_test_split(image: Path, source: Path) -> bool:
    """Whether a photo is in the source's Test split (Roboflow exports test/images/...)."""
    return image.relative_to(source).parts[0] == "test"


def write_holdout_yaml(out_dir: Path, targets: list[str]) -> None:
    # No `path:`, so Ultralytics reads the folders relative to this file, wherever the dataset
    # was unzipped. It wants train and val keys; both point at the held-out photos.
    names = "\n".join(f"  {i}: {name}" for i, name in enumerate(targets))
    (out_dir / "haul_test.yaml").write_text(
        "# Our own haul photos, held out of training (the Test split of our Roboflow project).\n"
        "# Made by merge_datasets.py. Score a model on them, from ml/:\n"
        "#   yolo val model=<best.pt> data=data/grocery/haul_test.yaml\n"
        f"train: images/{HOLDOUT}\nval: images/{HOLDOUT}\n\nnames:\n{names}\n",
        encoding="utf-8",
    )


def print_report(reports, targets, boxes, images_per_split, unknown, write, out_dir) -> None:
    index = set(targets)
    print("\n=== Sources ===")
    for r in reports:
        print(
            f"\n{r.name}: {r.images} images, {r.kept} kept, {r.duplicates} duplicates, "
            f"{r.skipped_unknown} skipped (unknown class)"
            + (f", {r.bad_lines} unreadable label lines" if r.bad_lines else "")
        )
        for name, count in r.classes.most_common():
            target = canonical(name, index)
            where = (
                f"-> {target}"
                if target
                else "dropped (see DROP)"
                if is_dropped(name)
                else "UNKNOWN"
            )
            print(f"  {name!s:28} {count:6} boxes  {where}")

    splits = [s for s, _ in SPLITS] + ([HOLDOUT] if images_per_split[HOLDOUT] else [])
    print("\n=== Merged dataset ===")
    print("images: " + ", ".join(f"{s} {images_per_split[s]}" for s in splits))
    print("\n  " + f"{'class':16}" + "".join(f" {s:>9}" for s in splits))
    for name in targets:
        counts = [boxes[s][name] for s in splits]
        trained = sum(counts[: len(SPLITS)])  # held-out boxes don't teach the model anything
        flag = "  <- no boxes at all" if not trained else ""
        if 0 < trained < FEW_BOXES:
            flag = f"  <- only {trained} boxes, add more photos"
        print(f"  {name:16}" + "".join(f" {c:9}" for c in counts) + flag)

    own = [r.name for r in reports if r.name in HOLDOUT_SOURCES]
    if own and not images_per_split[HOLDOUT]:
        print(
            f"\nNo held-out haul photos: {', '.join(own)} has none in its Test split. In "
            "Roboflow, put about a quarter of the photos in Test, then generate a new version."
        )
    elif images_per_split[HOLDOUT]:
        print(f"\n{images_per_split[HOLDOUT]} haul photos held out of training ({HOLDOUT}).")

    if unknown:
        print("\n=== Classes not in data.yaml (their photos were skipped) ===")
        for name, sources in sorted(unknown.items(), key=lambda kv: suggest(kv[0])):
            print(f"  {name!s:28} -> would be {suggest(name):18} in {', '.join(sorted(sources))}")
        print(
            "Add each suggested name to `names:` in data.yaml (to learn it), or add the source "
            "name to SYNONYMS in this script (another name for a class we have) or DROP (not food)."
        )
    if write:
        print(f"\nWrote {out_dir}. Next: python grocery_detector/train.py")
    else:
        print("\n(--inspect: nothing was written)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspect", action="store_true", help="report only, write nothing")
    parser.add_argument("--sources", type=Path, default=SOURCES_DIR)
    parser.add_argument("--data", type=Path, default=DATA_YAML)
    args = parser.parse_args()

    data_cfg = yaml.safe_load(args.data.read_text(encoding="utf-8"))
    out_dir = (ML_DIR / data_cfg["path"]).resolve()
    sys.exit(merge(args.sources, out_dir, args.data, write=not args.inspect))


if __name__ == "__main__":
    main()
