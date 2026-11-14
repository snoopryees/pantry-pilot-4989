"""Read a folder of receipts with Donut and score the item lines against hand-made ground truth.

    python receipt_reader/baseline.py data/raw/my_receipts
    python receipt_reader/baseline.py data/raw/my_receipts --model ../weights/receipt_reader

Reads the photos at the top of the folder (not subfolders), saves Donut's raw output to
<folder>/baseline/<photo>.json and prints a score for every photo listed in
<folder>/ground_truth.json. Run it before fine-tuning for the baseline, and again on the held-out
receipts after, so the two numbers are comparable.

Ground truth format: {"photo.png": {"total": 76.62, "lines": [{"kind": "item", "code": "1704012",
"name": "WELCH'S 60CT", "price": 16.49}, ...]}}. Only lines with kind "item" are scored.

An item counts as read when a predicted line has the same price and a name at least NAME_MATCH
similar (difflib ratio, ignoring case and punctuation). Each predicted line can match one item.
"""

import argparse
import json
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from PIL import Image

from try_cord_v2 import MODEL_ID, load_model, read_receipt

NAME_MATCH = 0.6
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
_PRICE = re.compile(r"-?\d+[.,]\d{2}")


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _text(value) -> str:
    return " ".join(_text(v) for v in value) if isinstance(value, list) else str(value or "")


def _price(value) -> float | None:
    found = _PRICE.findall(_text(value))
    return float(found[-1].replace(",", ".")) if found else None


def _normal(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _normal(a), _normal(b)).ratio()


def predicted_lines(parsed: dict) -> list[dict]:
    """Donut's menu lines as {"name", "price"}."""
    return [
        {"name": _text(line.get("nm")), "price": _price(line.get("price"))}
        for line in _as_list(parsed.get("menu"))
        if isinstance(line, dict)
    ]


def score(parsed: dict, truth: dict) -> dict:
    items = [line for line in truth["lines"] if line.get("kind") == "item"]
    predicted = predicted_lines(parsed)
    unused = list(range(len(predicted)))
    matched = codes = 0
    for item in items:
        best, best_score = None, 0.0
        for i in unused:
            line = predicted[i]
            if line["price"] is None or abs(line["price"] - item["price"]) > 0.005:
                continue
            similarity = max(
                _similarity(item["name"], line["name"]),
                _similarity(f"{item.get('code', '')} {item['name']}", line["name"]),
            )
            if similarity > best_score:
                best, best_score = i, similarity
        if best is not None and best_score >= NAME_MATCH:
            unused.remove(best)
            matched += 1
            code = item.get("code", "").split(" ")[0]
            if code and code in re.sub(r"\D", "", predicted[best]["name"]):
                codes += 1

    # "total" is one object, or a list of them when Donut sees more than one total block.
    totals = [
        _price(block.get("total_price"))
        for block in _as_list(parsed.get("total"))
        if isinstance(block, dict)
    ]
    total = next((t for t in totals if t is not None), None)
    return {
        "items": len(items),
        "predicted": len(predicted),
        "matched": matched,
        "codes": codes,
        "total_ok": total is not None and abs(total - truth.get("total", -1)) <= 0.005,
    }


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "-"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, help="folder of receipt photos")
    parser.add_argument("--model", default=MODEL_ID, help="model id or path to fine-tuned weights")
    args = parser.parse_args()

    truth_path = args.folder / "ground_truth.json"
    truth = json.loads(truth_path.read_text(encoding="utf-8")) if truth_path.exists() else {}
    photos = sorted(p for p in args.folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
    out_dir = args.folder / "baseline"
    out_dir.mkdir(exist_ok=True)

    processor, model, device = load_model(args.model)
    print(f"Model {args.model} on {device}\n")
    header = f"{'photo':16} {'items':>5} {'read':>5} {'pred':>5} {'prec':>5} {'recall':>6} "
    print(header + f"{'codes':>5} {'total':>5} {'secs':>5}")

    sums = {"items": 0, "predicted": 0, "matched": 0, "codes": 0, "totals": 0, "scored": 0}
    for photo in photos:
        start = time.perf_counter()
        parsed = read_receipt(Image.open(photo), processor, model, device)
        seconds = time.perf_counter() - start
        (out_dir / f"{photo.stem}.json").write_text(
            json.dumps(parsed, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if photo.name not in truth:
            print(f"{photo.name:16} (no ground truth, output saved) {seconds:5.1f}")
            continue
        s = score(parsed, truth[photo.name])
        for key in ("items", "predicted", "matched", "codes"):
            sums[key] += s[key]
        sums["totals"] += s["total_ok"]
        sums["scored"] += 1
        print(
            f"{photo.name:16} {s['items']:5} {s['matched']:5} {s['predicted']:5} "
            f"{_pct(s['matched'], s['predicted']):>5} {_pct(s['matched'], s['items']):>6} "
            f"{s['codes']:5} {'yes' if s['total_ok'] else 'no':>5} {seconds:5.1f}"
        )

    if sums["scored"]:
        print(
            f"\nAll {sums['scored']} receipts: item precision "
            f"{_pct(sums['matched'], sums['predicted'])}, recall "
            f"{_pct(sums['matched'], sums['items'])} ({sums['matched']}/{sums['items']} items), "
            f"codes read on {sums['codes']} of {sums['matched']} matched items, "
            f"total right on {sums['totals']}/{sums['scored']}."
        )
    print(f"Raw output saved in {out_dir}")


if __name__ == "__main__":
    main()
