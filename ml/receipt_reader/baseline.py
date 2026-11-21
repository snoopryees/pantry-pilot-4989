"""Read a folder of receipts with Donut and score the item lines against hand-made ground truth.

    python receipt_reader/baseline.py data/raw/my_receipts
    python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader --only walmart

Reads the photos at the top of the folder (not subfolders), saves the model's raw output to
<folder>/predictions-<model>/<photo>.json and prints a score for every photo with ground truth.
Run it on data/donut/test with the CORD model and with the fine-tuned weights, so the before and
after numbers are on the same held-out receipts.

Ground truth is the folder's metadata.jsonl (Donut format, written by prepare_data.py) or
ground_truth.json: {"photo.png": {"total": 76.62, "lines": [{"kind": "item", "code": "1704012",
"name": "WELCH'S 60CT", "price": 16.49}, ...]}}. Only plain items are scored, and totals only
where the ground truth has one.

Scoring rules are in scoring.py. chain_eval.py takes the saved output on to the code lookup.
"""

import argparse
import json
import time
from pathlib import Path

from PIL import Image

from scoring import load_truth, pct, score
from try_cord_v2 import MODEL_ID, load_model, read_auto, read_receipt, read_tiled

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, help="folder of receipt photos")
    parser.add_argument("--model", default=MODEL_ID, help="model id or path to fine-tuned weights")
    parser.add_argument("--only", default="", help="only photos whose name contains this, e.g. walmart")
    parser.add_argument("--tiles", action="store_true", help="read tall receipts in tiles")
    parser.add_argument(
        "--auto",
        action="store_true",
        help="what the app should run: tiles only when tall (half overlap), junk lines dropped",
    )
    args = parser.parse_args()
    mode = "-auto" if args.auto else "-tiles" if args.tiles else ""

    truth = load_truth(args.folder)
    photos = sorted(
        p
        for p in args.folder.iterdir()
        if p.suffix.lower() in IMAGE_SUFFIXES and args.only.lower() in p.name.lower()
    )
    out_dir = args.folder / f"predictions-{Path(args.model).name}{mode}"
    out_dir.mkdir(exist_ok=True)

    processor, model, device, task_prompt = load_model(args.model)
    print(f"Model {args.model} on {device}\n")
    header = f"{'photo':16} {'items':>5} {'read':>5} {'pred':>5} {'prec':>5} {'recall':>6} "
    print(header + f"{'codes':>5} {'total':>5} {'secs':>5}")

    # Real and synthetic test receipts are summed apart, so neither hides the other.
    keys = ("items", "predicted", "matched", "codes", "weighed", "weights", "dates", "dated",
            "counts", "counted")
    groups = {g: dict.fromkeys(keys + ("totals", "scored"), 0) for g in ("real", "synthetic")}
    with_total = 0
    for photo in photos:
        start = time.perf_counter()
        read = read_auto if args.auto else read_tiled if args.tiles else read_receipt
        parsed = read(Image.open(photo), processor, model, device, task_prompt)
        seconds = time.perf_counter() - start
        (out_dir / f"{photo.stem}.json").write_text(
            json.dumps(parsed, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if photo.name not in truth:
            print(f"{photo.name:16} (no ground truth, output saved) {seconds:5.1f}")
            continue
        s = score(parsed, truth[photo.name])
        sums = groups["synthetic" if photo.name.startswith("synth-") else "real"]
        for key in ("items", "predicted", "matched", "codes", "weighed", "weights"):
            sums[key] += s[key]
        sums["dates"] += bool(s["date_ok"])
        sums["dated"] += s["date_ok"] is not None
        sums["counts"] += bool(s["count_ok"])
        sums["counted"] += s["count_ok"] is not None
        sums["totals"] += bool(s["total_ok"])
        with_total += s["total_ok"] is not None
        sums["scored"] += 1
        total = "-" if s["total_ok"] is None else "yes" if s["total_ok"] else "no"
        print(
            f"{photo.name:16} {s['items']:5} {s['matched']:5} {s['predicted']:5} "
            f"{pct(s['matched'], s['predicted']):>5} {pct(s['matched'], s['items']):>6} "
            f"{s['codes']:5} {total:>5} {seconds:5.1f}"
        )

    for group, sums in groups.items():
        if not sums["scored"]:
            continue
        print(
            f"\n{group.capitalize()}, {sums['scored']} receipts: item precision "
            f"{pct(sums['matched'], sums['predicted'])}, recall "
            f"{pct(sums['matched'], sums['items'])} ({sums['matched']}/{sums['items']} items), "
            f"codes read on {sums['codes']} of {sums['matched']} matched items"
            + (f", weights exact on {sums['weights']} of {sums['weighed']}" if sums["weighed"] else "")
            + (f", date right on {sums['dates']}/{sums['dated']}" if sums["dated"] else "")
            + (f", items sold right on {sums['counts']}/{sums['counted']}"
               if sums["counted"] else "")
            + (f", total right on {sums['totals']}/{with_total}." if with_total else ".")
        )
    print(f"Raw output saved in {out_dir}")


if __name__ == "__main__":
    main()
