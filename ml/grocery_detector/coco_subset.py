"""Add COCO's everyday food photos to the detector's training data, as another source.

    python grocery_detector/coco_subset.py --dry-run          # count what it would take
    python grocery_detector/coco_subset.py                    # into data/sources/coco-food/
    python grocery_detector/coco_subset.py --classes banana   # only banana photos

COCO labels 5 of our classes: banana, apple, orange, broccoli and carrot. Its photos are everyday
scenes (kitchens, tables, hands, bags), much closer to a haul photo than store shelves, and
training on them helps the fine-tuned model keep the COCO pretraining that yolo26n.pt starts with.

It downloads COCO 2017's annotations (~250 MB zip, kept in data/coco/), picks photos, downloads
only those photos (not the 18 GB image zips), and writes a YOLO source in data/sources/coco-food/
that merge_datasets.py picks up like any Roboflow export. Run merge_datasets.py afterwards.

COCO only labels those 5 foods, so a photo with tomatoes or lemons in it would teach the model
they're background. To limit that, it skips:
- photos with prepared food (sandwich, pizza, cake...): salads and toppings hide unlabelled produce
- photos with a bowl (fruit bowls mix in pears, lemons and grapes that COCO doesn't label)
- with --strict, photos with a dining table too (fewer photos, fewer unlabelled foods)
- photos where every food box is tiny (a banana in the far background teaches little)
Other COCO objects (people, cups, chairs) lose their boxes and the photo is kept.

Apple and orange are already our biggest classes, so --max-per-class (default 1500) caps how many
photos each class can bring in. Photos are taken in a fixed order, so a rerun picks the same ones.

COCO's annotations are CC BY 4.0; each photo keeps its own Flickr licence, counted in
data/sources/coco-food/LICENCES.txt. Some are non-commercial (fine for a class project).
"""

import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ML_DIR = Path(__file__).resolve().parents[1]
COCO_DIR = ML_DIR / "data" / "coco"
OUT_DIR = ML_DIR / "data" / "sources" / "coco-food"

ANNOTATIONS_URL = "http://images.cocodataset.org/annotations/annotations_trainval2017.zip"
SPLITS = ("train2017", "val2017")

# COCO category names that are our classes (same names as data.yaml).
FOOD = ("banana", "apple", "orange", "broccoli", "carrot")
# Photos with any of these are skipped: they usually hold food COCO doesn't label.
RISKY = {"sandwich", "hot dog", "pizza", "donut", "cake", "bowl"}
RISKY_STRICT = RISKY | {"dining table"}

MIN_FOOD_AREA = 0.005  # at least one food box must cover this much of the photo
WORKERS = 16


def fetch(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as res, tmp.open("wb") as f:
        while chunk := res.read(1 << 20):
            f.write(chunk)
    tmp.replace(dest)


def annotations(split: str) -> dict:
    """COCO's instances_<split>.json, downloading and unzipping the annotations once."""
    path = COCO_DIR / "annotations" / f"instances_{split}.json"
    if not path.exists():
        zip_path = COCO_DIR / "annotations_trainval2017.zip"
        if not zip_path.exists():
            COCO_DIR.mkdir(parents=True, exist_ok=True)
            print(f"Downloading COCO annotations (~250 MB) -> {zip_path}")
            fetch(ANNOTATIONS_URL, zip_path)
        with zipfile.ZipFile(zip_path) as z:
            for s in SPLITS:
                z.extract(f"annotations/instances_{s}.json", COCO_DIR)
    print(f"Reading {path.name} (the train file needs a few GB of RAM)")
    return json.loads(path.read_text(encoding="utf-8"))


def order_key(image_id: int) -> str:
    """A fixed shuffle: the same photos win the per-class cap on every run."""
    return hashlib.sha1(str(image_id).encode()).hexdigest()


def select(coco: dict, classes: tuple[str, ...], risky: set[str], counts: Counter, cap: int):
    """[(image, [(class index, cx, cy, w, h)])] for the photos worth keeping from one split."""
    names = {c["id"]: c["name"] for c in coco["categories"]}
    images = {img["id"]: img for img in coco["images"]}
    by_image: dict[int, list] = {}
    for ann in coco["annotations"]:
        by_image.setdefault(ann["image_id"], []).append(ann)

    picked = []
    for image_id in sorted(by_image, key=order_key):
        anns = by_image[image_id]
        found = {names[a["category_id"]] for a in anns}
        wanted = found & set(classes)
        if not wanted or found & risky:
            continue
        if all(counts[c] >= cap for c in wanted):
            continue

        img = images[image_id]
        w, h = img["width"], img["height"]
        boxes, biggest = [], 0.0
        for a in anns:
            name = names[a["category_id"]]
            if name not in FOOD:
                continue  # people, cups, chairs: not food, the photo is still fine
            if name not in classes:
                boxes = None  # a food we were told to leave out would become background
                break
            x, y, bw, bh = a["bbox"]
            biggest = max(biggest, bw * bh / (w * h))
            # Crowd boxes (a whole pile in one box) are kept: unboxed, the pile would be background.
            boxes.append((classes.index(name), (x + bw / 2) / w, (y + bh / 2) / h, bw / w, bh / h))
        if not boxes or biggest < MIN_FOOD_AREA:
            continue

        counts.update(wanted)
        picked.append((img, boxes))
    return picked


def download(picked: list, out: Path) -> int:
    """Download the photos that aren't there yet. Returns how many failed."""
    (out / "images").mkdir(parents=True, exist_ok=True)
    todo = [img for img, _ in picked if not (out / "images" / img["file_name"]).exists()]
    print(f"Downloading {len(todo)} photos ({len(picked) - len(todo)} already downloaded)")

    def one(img: dict) -> bool:
        try:
            fetch(img["coco_url"], out / "images" / img["file_name"])
            return True
        except OSError as err:
            print(f"FAILED {img['file_name']}: {err}")
            return False

    failed = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for i, ok in enumerate(pool.map(one, todo), 1):
            failed += not ok
            if i % 500 == 0:
                print(f"  {i}/{len(todo)}")
    return failed


def write_source(picked: list, classes: tuple[str, ...], licences: dict, out: Path) -> None:
    labels = out / "labels"
    labels.mkdir(parents=True, exist_ok=True)
    keep = {Path(img["file_name"]).stem for img, _ in picked}
    for old in labels.glob("*.txt"):  # a rerun with other options: don't leave stale labels
        if old.stem not in keep:
            old.unlink()
            (out / "images" / f"{old.stem}.jpg").unlink(missing_ok=True)
    for img, boxes in picked:
        lines = [f"{c} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}" for c, cx, cy, w, h in boxes]
        (labels / f"{Path(img['file_name']).stem}.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

    (out / "data.yaml").write_text(
        yaml.safe_dump({"names": list(classes), "nc": len(classes)}, sort_keys=False),
        encoding="utf-8",
    )
    used = Counter(licences[img["license"]] for img, _ in picked)
    (out / "LICENCES.txt").write_text(
        "COCO 2017 (cocodataset.org). Annotations: CC BY 4.0. Photos keep their Flickr licence:\n"
        + "".join(f"{n:6}  {name}\n" for name, n in used.most_common()),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--classes", nargs="+", choices=FOOD, default=list(FOOD))
    parser.add_argument("--max-per-class", type=int, default=1500, help="photos per class")
    parser.add_argument("--strict", action="store_true", help="also skip photos with a table")
    parser.add_argument("--dry-run", action="store_true", help="count only, download no photos")
    args = parser.parse_args()

    # Use the OS certificate store, as download_datasets.py does (antivirus HTTPS scanning).
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass

    classes = tuple(args.classes)
    risky = RISKY_STRICT if args.strict else RISKY
    counts: Counter = Counter()
    picked, licences = [], {}
    for split in SPLITS:
        coco = annotations(split)
        licences.update({lic["id"]: lic["name"] for lic in coco["licenses"]})
        picked += select(coco, classes, risky, counts, args.max_per_class)
        del coco  # the train file is big: free it before the next one

    boxes = Counter(classes[b[0]] for _, bs in picked for b in bs)
    print(f"\n{len(picked)} photos")
    for name in classes:
        print(f"  {name:10} {counts[name]:5} photos {boxes[name]:6} boxes")
    if args.dry_run:
        print("\n(--dry-run: no photos downloaded)")
        return

    failed = download(picked, OUT_DIR)
    picked = [(img, b) for img, b in picked if (OUT_DIR / "images" / img["file_name"]).exists()]
    write_source(picked, classes, licences, OUT_DIR)
    print(f"\nWrote {OUT_DIR} ({len(picked)} photos).")
    print("Next: python grocery_detector/merge_datasets.py")
    if failed:
        sys.exit(f"{failed} photos failed to download: run it again to retry them.")


if __name__ == "__main__":
    main()
