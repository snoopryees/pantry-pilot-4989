"""Build the Donut fine-tuning dataset from our labelled receipts.

    python receipt_reader/prepare_data.py            # our photos cropped to their "crop" box
    python receipt_reader/prepare_data.py --no-crop  # whole photos, desk and all

Reads data/labelled/public_receipts/metadata.jsonl (Donut gt_parse format) and
data/raw/my_receipts/ground_truth.json (our own receipts, see baseline.py), and writes
data/donut/{train,validation,test}/ with the images and a metadata.jsonl each.

Labels use a compact schema so long receipts fit in Donut's 768 decoder tokens:
    {"store": "Walmart", "purchase_date": "2026-11-11",
     "items": [{"name": "PIZZA BUNS", "code": "627735267970", "price": "5.94"}, ...]}
"code" is the item code exactly as printed (a UPC, a Costco item number...); the API's
parse_receipt_code decides what it is. "type" is only written when a line isn't a plain item
(void, coupon, discount, deposit, fee), and "weight" only when there is one. Non-food items get
"food": false, so scores can count food only (what the pantry is for); train.py drops it.

The test receipts are fixed (TEST below) so before/after scores are always on the same receipts.
"""

import argparse
import json
import shutil
from pathlib import Path

from PIL import Image

DATA = Path(__file__).resolve().parent.parent / "data"
PUBLIC = DATA / "labelled" / "public_receipts"
OURS = DATA / "raw" / "my_receipts"
OUT = DATA / "donut"

# Held out from training: two of ours (Walmart Canada, Costco) and four public receipts.
TEST = {
    "walmart-3.png",
    "costco-1.png",
    "walmart_79.jpg",
    "walmart_147.jpg",
    "wholefoods_vancouver_010.jpg",
    "hit_20200724.jpg",
}
VALIDATION = {"walmart_123.jpg", "hit_20200703.jpg"}

# Non-food lines on the public Walmart test receipts (our own receipts carry a food flag).
NON_FOOD = {
    ("walmart_147.jpg", "PILLS WHITE"),  # Equate (Walmart health brand) code prefix
    ("walmart_147.jpg", "SH NYLON COL"),
    ("walmart_147.jpg", "HAND CLEANER"),
    ("walmart_147.jpg", "INJECTR CLNR"),
    ("walmart_79.jpg", "OT 20OZ TUM"),
    ("walmart_79.jpg", "M ATHLETICS"),
    ("walmart_79.jpg", "DEXAS 15X20"),
}


def _item(
    name: str, code: str, price: str, kind: str = "item", weight: str = "", food: bool = True
) -> dict:
    item = {}
    if name:
        item["name"] = name
    if code:
        item["code"] = code
    item["price"] = price
    if weight:
        item["weight"] = weight
    if kind != "item":
        item["type"] = kind
    if not food:
        item["food"] = False
    return item


def public_receipts() -> dict[str, dict]:
    receipts = {}
    for line in (PUBLIC / "metadata.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        parse = json.loads(row["ground_truth"])["gt_parse"]
        receipts[row["file_name"]] = {
            "store": parse.get("store", ""),
            "purchase_date": parse.get("purchase_date", ""),
            "items": [
                _item(
                    i["name"],
                    i["upc"],
                    i["price"],
                    i.get("type", "item"),
                    i.get("weight", ""),
                    food=(row["file_name"], i["name"]) not in NON_FOOD,
                )
                for i in parse.get("items", [])
            ],
        }
    return receipts


def our_receipts() -> dict[str, dict]:
    truth = json.loads((OURS / "ground_truth.json").read_text(encoding="utf-8"))
    receipts = {}
    for file_name, receipt in truth.items():
        if file_name.startswith("_"):
            continue
        receipts[file_name] = {
            "store": receipt["store"],
            "purchase_date": receipt["purchased_on"],
            "items": [
                _item(
                    line.get("name", ""),
                    line.get("code", ""),
                    f"{line['price']:.2f}",
                    line["kind"],
                    food=line.get("food", True),
                )
                for line in receipt["lines"]
            ],
        }
    return receipts


def our_crops() -> dict[str, tuple[int, int, int, int]]:
    """Crop boxes around each of our receipts (standing in for the scan screen's frame)."""
    truth = json.loads((OURS / "ground_truth.json").read_text(encoding="utf-8"))
    return {name: tuple(r["crop"]) for name, r in truth.items() if isinstance(r, dict) and "crop" in r}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-crop", action="store_true", help="keep our photos uncropped")
    args = parser.parse_args()

    receipts = {
        **{(PUBLIC, name): parse for name, parse in public_receipts().items()},
        **{(OURS, name): parse for name, parse in our_receipts().items()},
    }
    crops = {} if args.no_crop else our_crops()
    if OUT.exists():
        shutil.rmtree(OUT)
    rows: dict[str, list[str]] = {"train": [], "validation": [], "test": []}
    for (folder, name), parse in sorted(receipts.items(), key=lambda kv: kv[0][1]):
        split = "test" if name in TEST else "validation" if name in VALIDATION else "train"
        (OUT / split).mkdir(parents=True, exist_ok=True)
        if folder == OURS and name in crops:
            Image.open(folder / name).crop(crops[name]).save(OUT / split / name)
        else:
            shutil.copy2(folder / name, OUT / split / name)
        ground_truth = json.dumps({"gt_parse": parse}, ensure_ascii=False)
        rows[split].append(json.dumps({"file_name": name, "ground_truth": ground_truth}))

    for split, lines in rows.items():
        (OUT / split / "metadata.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{split:10} {len(lines):3} receipts")
    missing = (TEST | VALIDATION) - {name for _, name in receipts}
    if missing:
        raise SystemExit(f"Held-out receipts not found: {sorted(missing)}")


if __name__ == "__main__":
    main()
