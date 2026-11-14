"""Measure the whole receipt chain: photo -> Donut -> printed code -> barcode -> Open Food Facts.

    python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader --only walmart
    ../api/.venv/Scripts/python receipt_reader/chain_eval.py data/donut/test --only walmart

Run baseline.py first: this reads its saved output (<folder>/predictions-<model>/), so it needs no
GPU. It needs the API's venv instead, because it uses the API's own parse_receipt_code and
Open Food Facts lookup, the same code /receipts will use.

For every true item on every receipt it checks, in order:
  read     Donut found the line (right price, similar name; see scoring.py)
  code     the code Donut printed for it is exactly the true code
  in OFF   the true code's barcode is on Open Food Facts at all (the best the chain can do)
  right    the code Donut read finds that same product
  wrong    the code Donut read finds a different product (worse than finding nothing)

Lookups are spaced out and saved to <folder>/off_cache.json, so reruns don't hit the rate limit.
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from scoring import load_truth, match_items, pct, printed_code

API = Path(__file__).resolve().parents[2] / "api"
sys.path.insert(0, str(API))

from app.services.openfoodfacts import lookup_upc  # noqa: E402
from app.services.receipt_codes import ReceiptFormat, parse_receipt_code  # noqa: E402

# Which code format each receipt uses. Our receipts are Walmart Canada; the public ones are US.
# In the app this has to come from the receipt header or the user's region (see README).
FORMATS: dict[str, ReceiptFormat] = {"walmart-": "walmart_ca", "costco-": "costco"}
PAUSE_SECONDS = 1.5  # between real lookups, to stay under Open Food Facts' rate limit


def receipt_format(photo: str) -> ReceiptFormat:
    return next((fmt for prefix, fmt in FORMATS.items() if photo.startswith(prefix)), "default")


class Lookups:
    """Open Food Facts answers, saved to a file so reruns don't look anything up twice."""

    def __init__(self, path: Path):
        self.path = path
        self.answers: dict[str, str | None] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )

    async def product(self, barcode: str) -> str | None:
        """The product's name and brand, or None if Open Food Facts doesn't have it."""
        if barcode not in self.answers:
            time.sleep(PAUSE_SECONDS)
            found = await lookup_upc(barcode)
            self.answers[barcode] = (
                f"{found.get('product_name') or '?'} ({found.get('brands') or '?'})" if found else None
            )
            self.path.write_text(json.dumps(self.answers, indent=2), encoding="utf-8")
        return self.answers[barcode]


def barcode(code: str, fmt: ReceiptFormat) -> str | None:
    parsed = parse_receipt_code(code, fmt)
    return parsed.value if parsed.kind == "barcode" else None


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, help="test folder that baseline.py has read")
    parser.add_argument("--predictions", default="predictions-receipt_reader")
    parser.add_argument("--only", default="", help="only photos whose name contains this")
    parser.add_argument("-v", "--verbose", action="store_true", help="print every item")
    args = parser.parse_args()

    truth = load_truth(args.folder)
    lookups = Lookups(args.folder / "off_cache.json")
    predictions = args.folder / args.predictions
    sums = dict.fromkeys(("items", "read", "code", "in_off", "right", "wrong"), 0)

    print(f"{'photo':16} {'format':10} {'items':>5} {'read':>5} {'code':>5} {'in OFF':>6} ", end="")
    print(f"{'right':>5} {'wrong':>5}")
    for photo in sorted(truth):
        if args.only.lower() not in photo.lower():
            continue
        saved = predictions / f"{Path(photo).stem}.json"
        if not saved.exists():
            print(f"{photo:16} no saved prediction, run baseline.py first")
            continue
        fmt = receipt_format(photo)
        pairs, _ = match_items(json.loads(saved.read_text(encoding="utf-8")), truth[photo])
        row = dict.fromkeys(sums, 0)
        for item, line in pairs:
            row["items"] += 1
            true_barcode = barcode(item["code"], fmt)
            true_product = await lookups.product(true_barcode) if true_barcode else None
            row["in_off"] += true_product is not None
            read_code = printed_code(line) if line else ""
            read_barcode = barcode(read_code, fmt) if read_code else None
            found = await lookups.product(read_barcode) if read_barcode else None
            right = found is not None and read_barcode == true_barcode
            wrong = found is not None and read_barcode != true_barcode
            row["read"] += line is not None
            row["code"] += bool(read_code) and read_code == item["code"]
            row["right"] += right
            row["wrong"] += wrong
            if args.verbose:
                status = "RIGHT" if right else "WRONG" if wrong else "-"
                print(
                    f"    {item['name'][:18]:18} true {item['code']:14} read {read_code or '-':14}"
                    f" {status:5} {found or true_product or ''}"
                )
        for key in sums:
            sums[key] += row[key]
        print(
            f"{photo:16} {fmt:10} {row['items']:5} {row['read']:5} {row['code']:5} "
            f"{row['in_off']:6} {row['right']:5} {row['wrong']:5}"
        )

    n = sums["items"]
    print(
        f"\n{n} items: Donut read {sums['read']} ({pct(sums['read'], n)}), "
        f"code exact on {sums['code']} ({pct(sums['code'], n)}).\n"
        f"Open Food Facts has {sums['in_off']} of them ({pct(sums['in_off'], n)}), the best the "
        f"chain can do.\nEnd to end, the right product was found for {sums['right']} "
        f"({pct(sums['right'], n)}); a wrong product for {sums['wrong']}."
    )


if __name__ == "__main__":
    asyncio.run(main())
