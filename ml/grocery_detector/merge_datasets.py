"""Merge several YOLO datasets (Roboflow Universe exports, our own haul photos) into one.

    python grocery_detector/merge_datasets.py --inspect   # list every source's classes only
    python grocery_detector/merge_datasets.py             # rebuild ml/data/grocery/

Every folder in ml/data/sources/ with a data.yaml is a source (except EXCLUDED_SOURCES):
download_datasets.py puts the Universe datasets there, and our own labelled haul photos go there
too (export them from Roboflow or Label Studio in YOLO format). Each source numbers its classes
its own way, so this:

1. Renames every source class onto the `names:` in data.yaml ("Tomatoes", "tomato_red" ->
   tomato), using SYNONYMS and simple plurals. Non-food classes in DROP lose their boxes and the
   photo is kept.
2. Skips whole images that contain a class it doesn't know, or a food in SKIP (foods we don't
   learn that look like ones we do: gourds, beans, coriander). Keeping them without that box would
   teach the model that the food is background. --inspect lists unknown classes: add each one to
   data.yaml (to learn it), SYNONYMS (another name for one we have), SKIP (a food we don't learn)
   or DROP (not food). SOURCE_CLASSES fixes a class that one source names differently.
3. Turns polygon labels (segmentation exports) into boxes.
4. Drops duplicate photos: exact copies, and the same photo re-encoded or resized by another
   source (a hash of a small greyscale thumbnail, compared across sources only).
5. Keeps each source's own train/valid/test split. Roboflow splits a dataset before it augments
   it, so the augmented copies of one photo all land in the same split; splitting the copies one
   by one would put near-identical photos in train and val and inflate the val score. Sources
   without split folders (the COCO subset, our own exports) are split 70/20/10 by a hash of each
   photo, and sources in TRAIN_ONLY_SOURCES (synthetic photos) go to train only, so val and test
   stay real photos.
6. Holds out our own real haul photos: the Test split of each source in HOLDOUT_SOURCES goes to
   haul_test instead, which training never sees, with haul_test.yaml to score a model on it:
       yolo val model=<best.pt> data=data/grocery/haul_test.yaml
   The other split scores only show how well the model does on photos like the datasets'; this
   one shows how it does on photos like the app's. A copy of a held-out photo in another source
   is dropped, so it can't leak into training. Building the dataset without our own project
   stops with an error (it once went unnoticed for weeks); --allow-no-haul builds it anyway.

The output (ml/data/grocery/images|labels/train|val|test|haul_test) is rebuilt from scratch on
every run.
"""

import argparse
import hashlib
import io
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from PIL import Image

ML_DIR = Path(__file__).resolve().parents[1]
SOURCES_DIR = ML_DIR / "data" / "sources"
DATA_YAML = Path(__file__).resolve().parent / "data.yaml"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLITS = (("train", 70), ("val", 90), ("test", 100))  # cumulative percent
# A source's own split folders (Roboflow exports train/, valid/, test/) -> our split names.
SOURCE_SPLITS = {"train": "train", "valid": "val", "val": "val", "test": "test"}
FEW_BOXES = 150  # warn when a class has fewer boxes than this to learn from
FEW_PHOTOS = 40  # ... or appears in fewer photos (one store-bin photo can hold 160 boxes)

# Our own Roboflow project (OWN_PROJECT in download_datasets.py): its Test split is held out.
HOLDOUT_SOURCES = {"pantry-pilot-groceries"}
HOLDOUT = "haul_test"

# Synthetic photos (grocery_detector/synthetic.py): they only ever teach, so they all go to train
# and never stand in for real photos in val or test.
TRAIN_ONLY_SOURCES = {"pantry-pilot-synthetic"}

# Sources we've stopped using. Listed here as well as removed from download_datasets.py, so a
# folder left over from an earlier download can't sneak back into the merge.
EXCLUDED_SOURCES = {
    "produce-compilation",  # frames of one promo video: little variety, leaks between splits
}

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
    # Packaged goods: they have barcodes, so they come in through the receipt instead. They look
    # nothing like loose produce, so a photo of them is a useful "no food here" example.
    "milk",
    "juice",
    "egg",
    "spam",
    "slice_cheeze",
    "cereal",
}
# Brand-name packaged products (e.g. "Arla-Standard-Milk" in grocery-detection-vud86).
DROP_PREFIXES = ("arla_", "alpro_", "oatly_", "tropicana_", "bravo_", "god_morgon_", "garant_")

# Food we don't learn (12k tiny soybean boxes would swamp every other class, FoodKeeper has no
# figs, gourds or sapodilla, and the rest have under 10 boxes). Unlike DROP, the whole photo is
# skipped: these look like foods we do learn (gourds like cucumber and zucchini, beans like peas
# and okra, coriander like spinach), so a photo of them with no box would teach the model to
# ignore those.
SKIP = {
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

# A class one source uses differently from the others, checked before SYNONYMS and SKIP:
# {source folder: {its class (normalized): our class, or None to skip the photo as a lookalike}}.
SOURCE_CLASSES = {
    "vegetables-eyyop": {"pepper": "chili_pepper"},  # its "pepper" is a long green chilli
    "vegetables-8p9jz": {"orange": None},  # green sweet limes (mosambi), not oranges or limes
}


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


def is_skipped(name: str) -> bool:
    n = normalize(name)
    return n in SKIP or n.removesuffix("s") in SKIP


def resolve(name: str, source: str, targets) -> tuple[str | None, bool]:
    """(the data.yaml class a source class means or None, whether it makes us skip the photo)."""
    override = SOURCE_CLASSES.get(source, {})
    n = normalize(name)
    if n in override:
        return override[n], override[n] is None
    return canonical(name, targets), is_skipped(name)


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


def split_of(image: Path, source: Path, digest: str) -> str:
    """The split a photo goes to: train for synthetic sources, else the source's own split folder
    (train/, valid/, test/), else 70/20/10 by a hash of the photo."""
    if source.name in TRAIN_ONLY_SOURCES:
        return "train"
    own = SOURCE_SPLITS.get(image.relative_to(source).parts[0])
    return own or split_for(digest)


def thumbnail_hash(data: bytes) -> int | None:
    """A difference hash of a 17x16 greyscale thumbnail (256 bits). The same photo re-encoded or
    resized by another source differs in a bit or two; unrelated photos differ in 80 or more.
    None if the image can't be read."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.draft("L", (128, 128))  # JPEGs decode at a fraction of full size: much faster
            pixels = img.convert("L").resize((17, 16), Image.Resampling.BILINEAR).tobytes()
    except OSError:
        return None
    bits = 0
    for row in range(16):
        for col in range(16):
            bits = bits << 1 | (pixels[row * 17 + col] > pixels[row * 17 + col + 1])
    return bits


NEAR_DUPLICATE_BITS = 12  # of 256: at most this many differing bits is the same photo


class ThumbnailIndex:
    """Thumbnail hashes seen so far, found again within NEAR_DUPLICATE_BITS. Each hash is filed
    under its 16 slices of 16 bits; two hashes that close share at least 4 slices exactly, so only
    those buckets need checking."""

    SLICES = 16
    # Slices from flat areas (white backgrounds) would put every studio shot in one bucket: skipped.
    FLAT = frozenset({0x0000, 0xFFFF})

    def __init__(self) -> None:
        self.buckets = [defaultdict(list) for _ in range(self.SLICES)]
        self.exact: dict[int, str] = {}

    def other_source(self, thumb: int, source: str) -> str | None:
        """The other source that already has this photo, or None (and remember this one)."""
        if self.exact.get(thumb, source) != source:
            return self.exact[thumb]
        keys = [(thumb >> (16 * i)) & 0xFFFF for i in range(self.SLICES)]
        for bucket, key in zip(self.buckets, keys, strict=True):
            if key in self.FLAT:
                continue
            for other, other_source in bucket[key]:
                if other_source != source and (thumb ^ other).bit_count() <= NEAR_DUPLICATE_BITS:
                    return other_source
        self.exact.setdefault(thumb, source)
        for bucket, key in zip(self.buckets, keys, strict=True):
            if key not in self.FLAT:
                bucket[key].append((thumb, source))
        return None


@dataclass
class SourceReport:
    name: str
    classes: Counter = field(default_factory=Counter)  # source class -> boxes
    images: int = 0
    kept: int = 0
    duplicates: int = 0
    near_duplicates: int = 0
    skipped_unknown: int = 0
    skipped_lookalike: int = 0
    bad_lines: int = 0


def find_sources(sources_dir: Path) -> list[Path]:
    found = sorted(p.parent for p in sources_dir.glob("*/data.yaml"))
    skipped = [p.name for p in found if p.name in EXCLUDED_SOURCES]
    if skipped:
        print(f"Ignoring excluded sources: {', '.join(skipped)}")
    return [p for p in found if p.name not in EXCLUDED_SOURCES]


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


def merge(
    sources_dir: Path, out_dir: Path, data_yaml: Path, write: bool, allow_no_haul: bool = False
) -> int:
    targets = load_names(data_yaml)
    index = {name: i for i, name in enumerate(targets)}
    sources = find_sources(sources_dir)
    if not sources:
        sys.exit(
            f"No datasets in {sources_dir}. Run grocery_detector/download_datasets.py, or unzip "
            "a YOLO export into its own folder there."
        )
    if write and not allow_no_haul and not any(s.name in HOLDOUT_SOURCES for s in sources):
        sys.exit(
            f"Our own haul photos ({', '.join(sorted(HOLDOUT_SOURCES))}) aren't in {sources_dir}, "
            "so the model would train without a single photo like the app's, and haul_test "
            "couldn't score it. Run grocery_detector/download_datasets.py with the API key of the "
            "workspace that owns the project, or pass --allow-no-haul to build without them."
        )

    if write:
        (out_dir / "haul_test.yaml").unlink(missing_ok=True)
        for sub in ("images", "labels"):
            shutil.rmtree(out_dir / sub, ignore_errors=True)
            for split in (*(s for s, _ in SPLITS), HOLDOUT):
                (out_dir / sub / split).mkdir(parents=True, exist_ok=True)

    seen: set[str] = set()
    thumbnails = ThumbnailIndex()
    boxes = defaultdict(Counter)  # split -> target class -> boxes
    photos = defaultdict(Counter)  # split -> target class -> photos with at least one box of it
    images_per_split = Counter()
    unknown = defaultdict(set)  # source class -> sources that have it
    reports = {}

    # Every photo, held-out ones first: a copy of one elsewhere is then the duplicate that's
    # dropped, so a held-out photo can't also be trained on.
    queue = []
    for source in sources:
        reports[source.name] = SourceReport(source.name)
        names = load_names(source / "data.yaml")
        for image in sorted(p for p in source.rglob("*") if p.suffix.lower() in IMAGE_EXTS):
            held_out = source.name in HOLDOUT_SOURCES and is_test_split(image, source)
            queue.append((not held_out, source, names, image))
    queue.sort(key=lambda p: p[0])  # stable: otherwise in source order

    for trained, source, names, image in queue:
        report = reports[source.name]
        report.images += 1
        labels = read_labels(label_path(image), names, report)
        report.classes.update(name for name, _ in labels)

        kept, has_unknown, has_lookalike = [], False, False
        for name, box in labels:
            target, lookalike = resolve(name, source.name, index)
            if target is not None:
                kept.append((index[target], box))
            elif lookalike:
                has_lookalike = True
            elif not is_dropped(name):
                has_unknown = True
                unknown[name].add(source.name)
        if has_unknown:
            report.skipped_unknown += 1
            continue
        if has_lookalike:
            report.skipped_lookalike += 1
            continue

        data = image.read_bytes()
        digest = hashlib.sha1(data).hexdigest()
        if digest in seen:
            report.duplicates += 1
            continue
        seen.add(digest)
        # The same photo in another source (re-encoded or resized), compared across sources only:
        # within a source, Roboflow's augmented copies differ and stay together in one split.
        thumb = thumbnail_hash(data)
        if thumb is not None and thumbnails.other_source(thumb, source.name):
            report.near_duplicates += 1
            continue
        report.kept += 1

        split = split_of(image, source, digest) if trained else HOLDOUT
        images_per_split[split] += 1
        for cls, _ in kept:
            boxes[split][targets[cls]] += 1
        for cls in {cls for cls, _ in kept}:
            photos[split][targets[cls]] += 1
        if write:
            stem = f"{source.name}_{digest[:12]}"
            (out_dir / "images" / split / f"{stem}{image.suffix.lower()}").write_bytes(data)
            lines = [f"{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}" for cls, (cx, cy, w, h) in kept]
            (out_dir / "labels" / split / f"{stem}.txt").write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )

    if write and images_per_split[HOLDOUT]:
        write_holdout_yaml(out_dir, targets)
    print_report(
        list(reports.values()), targets, boxes, photos, images_per_split, unknown, write, out_dir
    )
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


def print_report(
    reports, targets, boxes, photos, images_per_split, unknown, write, out_dir
) -> None:
    index = set(targets)
    print("\n=== Sources ===")
    for r in reports:
        print(
            f"\n{r.name}: {r.images} images, {r.kept} kept, {r.duplicates} duplicates, "
            f"{r.near_duplicates} copies of a photo in another source, "
            f"{r.skipped_unknown} skipped (unknown class), "
            f"{r.skipped_lookalike} skipped (see SKIP)"
            + (f", {r.bad_lines} unreadable label lines" if r.bad_lines else "")
        )
        for name, count in r.classes.most_common():
            target, lookalike = resolve(name, r.name, index)
            where = (
                f"-> {target}"
                if target
                else "photo skipped (see SKIP, SOURCE_CLASSES)"
                if lookalike
                else "dropped (see DROP)"
                if is_dropped(name)
                else "UNKNOWN"
            )
            print(f"  {name!s:28} {count:6} boxes  {where}")

    splits = [s for s, _ in SPLITS] + ([HOLDOUT] if images_per_split[HOLDOUT] else [])
    print("\n=== Merged dataset ===")
    print("images: " + ", ".join(f"{s} {images_per_split[s]}" for s in splits))
    print("\nboxes per split, then the photos they're in (train + val + test):")
    print("  " + f"{'class':16}" + "".join(f" {s:>9}" for s in splits) + f" {'photos':>9}")
    for name in targets:
        counts = [boxes[s][name] for s in splits]
        trained = sum(counts[: len(SPLITS)])  # held-out boxes don't teach the model anything
        in_photos = sum(photos[s][name] for s, _ in SPLITS)
        flag = "  <- no boxes at all" if not trained else ""
        if 0 < trained < FEW_BOXES:
            flag = f"  <- only {trained} boxes, add more photos"
        elif 0 < in_photos < FEW_PHOTOS:
            flag = f"  <- in only {in_photos} photos, add more"
        print(f"  {name:16}" + "".join(f" {c:9}" for c in counts) + f" {in_photos:9}" + flag)

    own = [r.name for r in reports if r.name in HOLDOUT_SOURCES]
    if not own:
        print(
            f"\nNo held-out haul photos: {', '.join(sorted(HOLDOUT_SOURCES))} isn't among the "
            "sources. Download it with download_datasets.py (with the key of the workspace that "
            "owns it)."
        )
    elif not images_per_split[HOLDOUT]:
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
            "name to SYNONYMS in this script (another name for a class we have), SKIP (a food we "
            "don't learn) or DROP (not food)."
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
    parser.add_argument(
        "--allow-no-haul",
        action="store_true",
        help="build without our own haul photos (no haul_test, and no photos like the app's)",
    )
    args = parser.parse_args()

    data_cfg = yaml.safe_load(args.data.read_text(encoding="utf-8"))
    out_dir = (ML_DIR / data_cfg["path"]).resolve()
    write = not args.inspect
    sys.exit(merge(args.sources, out_dir, args.data, write, allow_no_haul=args.allow_no_haul))


if __name__ == "__main__":
    main()
