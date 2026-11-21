"""Build the Donut fine-tuning dataset from our labelled receipts.

    python receipt_reader/prepare_data.py               # real receipts only
    python receipt_reader/prepare_data.py --synthetic   # plus data/synthetic/ (synth.py) in train
    python receipt_reader/prepare_data.py --no-crop     # our photos whole, desk and all
    python receipt_reader/prepare_data.py --synthetic --synthetic-test   # + held-out synthetic test

--synthetic-test adds data/synthetic_test/ (synth.py --test) to the test split, next to the real
receipts: we can't collect enough real receipts to compare models, and the job is mostly reading
printed codes, which synthetic receipts test well. They're drawn with fonts and product names the
training receipts never use. baseline.py reports real and synthetic scores separately.

Reads data/labelled/public_receipts/metadata.jsonl (Donut gt_parse format) and the
ground_truth.json in data/raw/my_receipts/ (ours) and data/raw/web_receipts/ (found online), in
the format described in baseline.py, and writes data/donut/{train,validation,test}/ with the
images and a metadata.jsonl each. Photos with a "crop" box are cropped to it.

Labels use a compact schema so long receipts fit in Donut's 768 decoder tokens:
    {"store": "Walmart", "purchase_date": "2026-11-11",
     "items": [{"name": "PIZZA BUNS", "code": "627735267970", "price": "5.94"}, ...]}
"code" is the item code exactly as printed (a UPC, a Costco item number...); the API's
parse_receipt_code decides what it is. "type" is only written when a line isn't a plain item
(void, coupon, discount, deposit, fee), and "weight" only when there is one. Non-food items get
"food": false, so scores can count food only (what the pantry is for); train.py drops it.

The test receipts are fixed (TEST below) so before/after scores are always on the same receipts:
the real Walmart Canada receipts that have food on them. Synthetic receipts only ever go to train.
"""

import argparse
import json
import shutil
from pathlib import Path

from PIL import Image

DATA = Path(__file__).resolve().parent.parent / "data"
PUBLIC = DATA / "labelled" / "public_receipts"
OWN = [
    DATA / "raw" / "my_receipts",
    DATA / "raw" / "web_receipts",
    DATA / "raw" / "allen_receipts",
    DATA / "raw" / "jonathan_receipts",
    DATA / "raw" / "anthony_receipts",
]
SYNTHETIC = DATA / "synthetic"
SYNTHETIC_TEST = DATA / "synthetic_test"
OUT = DATA / "donut"

# Held out from training: every real Walmart Canada receipt with food on it. (Until 2026-11-14 the
# test set was 2 of ours and 4 public receipts; scores from before then aren't comparable.) Allen's
# 3 Walmart Canada receipts and Jonathan's 1 joined on 2026-11-17, and Anthony's 1 on 2026-11-18;
# walmart-allen-2 has no food, so it tests whether the reader invents lines. Jonathan's 12 more
# (walmart-jonathan-2..13, one Burnaby store, 1 to 51 lines) joined on 2026-11-20.
TEST = {
    *(f"walmart-jonathan-{n}.png" for n in range(2, 14)),
    "walmart-1.png",
    "walmart-2.png",
    "walmart-3.png",
    "walmart-on-1079.png",
    "walmart-allen-1.png",
    "walmart-allen-2.png",
    "walmart-allen-3.png",
    "walmart-jonathan-1.png",
    "walmart-anthony-1.png",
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


def _truth(folder: Path) -> dict:
    path = folder / "ground_truth.json"
    if not path.exists():
        return {}
    truth = json.loads(path.read_text(encoding="utf-8"))
    return {k: v for k, v in truth.items() if not k.startswith("_")}


def our_receipts(folder: Path) -> dict[str, dict]:
    truth = _truth(folder)
    receipts = {}
    for file_name, receipt in truth.items():
        if file_name.startswith("_"):
            continue
        receipts[file_name] = {
            "store": receipt["store"],
            "purchase_date": receipt.get("purchased_on", ""),
            "items": [
                _item(
                    line.get("name", ""),
                    line.get("code", ""),
                    f"{line['price']:.2f}",
                    line["kind"],
                    line.get("weight", ""),
                    food=line.get("food", True),
                )
                for line in receipt["lines"]
            ],
        }
        if receipt.get("items_sold") is not None:  # the "# ITEMS SOLD N" line, when printed
            receipts[file_name]["items_sold"] = receipt["items_sold"]
    return receipts


def crops(folder: Path) -> dict[str, tuple[int, int, int, int]]:
    """Crop boxes around each receipt (standing in for the scan screen's frame)."""
    return {name: tuple(r["crop"]) for name, r in _truth(folder).items() if "crop" in r}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-crop", action="store_true", help="keep our photos uncropped")
    parser.add_argument("--synthetic", action="store_true", help="add data/synthetic to train")
    parser.add_argument(
        "--synthetic-test", action="store_true", help="add data/synthetic_test to test"
    )
    args = parser.parse_args()

    receipts = {(PUBLIC, name): parse for name, parse in public_receipts().items()}
    extra = ([SYNTHETIC] if args.synthetic else []) + (
        [SYNTHETIC_TEST] if args.synthetic_test else []
    )
    if args.synthetic_test and not (SYNTHETIC_TEST / "ground_truth.json").exists():
        raise SystemExit("No synthetic test set: run synth.py 0 --test 200 first.")
    for folder in OWN + extra:
        receipts.update({(folder, name): parse for name, parse in our_receipts(folder).items()})
    boxes = {} if args.no_crop else {(f, n): box for f in OWN for n, box in crops(f).items()}
    if OUT.exists():
        shutil.rmtree(OUT)
    rows: dict[str, list[str]] = {"train": [], "validation": [], "test": []}
    for (folder, name), parse in sorted(receipts.items(), key=lambda kv: kv[0][1]):
        split = "test" if name in TEST else "validation" if name in VALIDATION else "train"
        if folder == SYNTHETIC:
            split = "train"
        elif folder == SYNTHETIC_TEST:
            split = "test"  # never trained on
        (OUT / split).mkdir(parents=True, exist_ok=True)
        if (folder, name) in boxes:
            Image.open(folder / name).crop(boxes[(folder, name)]).save(OUT / split / name)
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
