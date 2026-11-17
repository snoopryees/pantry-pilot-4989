"""Measure the whole receipt chain: photo -> Donut -> printed code -> barcode -> Open Food Facts.

    python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader --only walmart
    ../api/.venv/Scripts/python receipt_reader/chain_eval.py data/donut/test --only walmart

Run baseline.py first: this reads its saved output (<folder>/predictions-<model>/), so it needs no
GPU. It needs the API's venv instead, because it uses the API's own parse_receipt_code and
Open Food Facts lookup, the same code /receipts will use.

Only food items count by default (the pantry is for food; --all-items counts everything). For
every true item it checks, in order:
  read     Donut found the line (right price, similar name; see scoring.py). The name is then
           there for LLM name decoding, which isn't built yet.
  code     the code Donut printed for it is exactly the true code
  in OFF   the true code's barcode is on Open Food Facts at all (the best a barcode lookup can do)
  right    the code Donut read finds that same product
  wrong    the code Donut read finds a different product (worse than finding nothing)
  usable   the item can go in the pantry with no name decoding: the right product, or a produce
           PLU read exactly (loose produce has no barcode)

Lookups are spaced out and saved to ml/data/off_cache.json, so reruns don't hit the rate limit.
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from scoring import load_truth, match_items, pct, predicted_lines, printed_code

API = Path(__file__).resolve().parents[2] / "api"
sys.path.insert(0, str(API))

from app.services.openfoodfacts import lookup_upc  # noqa: E402
from app.services.receipt_codes import ReceiptFormat, code_format, parse_receipt_code  # noqa: E402

# Costco receipts are known by name; for other Walmart receipts the codes Donut read decide
# (code_format), as the app will do: newer Canadian receipts end every code in 0, older ones print
# US-style codes. Our own photos (walmart-*.png) are all Walmart Canada, so they're known by name
# too: when Donut misreads a receipt, guessing from its codes picked the wrong format, and the
# true codes were then looked up wrong. The public US scans are named walmart_*.
FORMATS: dict[str, ReceiptFormat] = {"costco-": "costco", "walmart-": "walmart_ca"}
PAUSE_SECONDS = 1.5  # between real lookups, to stay under Open Food Facts' rate limit
CACHE = Path(__file__).resolve().parents[1] / "data" / "off_cache.json"
COLUMNS = ("items", "read", "code", "in_off", "right", "wrong", "usable")


def receipt_format(photo: str, parsed) -> ReceiptFormat:
    named = next((fmt for prefix, fmt in FORMATS.items() if photo.startswith(prefix)), None)
    if named:
        return named
    return code_format([printed_code(line) for line in predicted_lines(parsed)])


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


async def check_item(item: dict, line: dict | None, fmt: ReceiptFormat, lookups: Lookups) -> dict:
    """One true item through the chain: {column: 0 or 1} plus what was read and found."""
    true_barcode = barcode(item["code"], fmt)
    true_product = await lookups.product(true_barcode) if true_barcode else None
    read_code = printed_code(line) if line else ""
    read_barcode = barcode(read_code, fmt) if read_code else None
    found = await lookups.product(read_barcode) if read_barcode else None
    right = found is not None and read_barcode == true_barcode
    code_ok = bool(read_code) and read_code == item["code"]
    plu_read = code_ok and parse_receipt_code(item["code"], fmt).kind == "plu"
    return {
        "items": 1,
        "read": int(line is not None),
        "code": int(code_ok),
        "in_off": int(true_product is not None),
        "right": int(right),
        "wrong": int(found is not None and not right),
        "usable": int(right or plu_read),
        "status": "RIGHT" if right else "WRONG" if found else "PLU" if plu_read else "-",
        "read_code": read_code,
        "product": found or true_product or "",
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, help="test folder that baseline.py has read")
    parser.add_argument("--predictions", default="predictions-receipt_reader")
    parser.add_argument("--only", default="", help="only photos whose name contains this")
    parser.add_argument("--all-items", action="store_true", help="count non-food items too")
    parser.add_argument("-v", "--verbose", action="store_true", help="print every item")
    args = parser.parse_args()

    truth = load_truth(args.folder)
    lookups = Lookups(CACHE)
    predictions = args.folder / args.predictions
    sums = dict.fromkeys(COLUMNS, 0)

    print(f"{'photo':16} {'format':10} " + " ".join(f"{c:>6}" for c in COLUMNS))
    for photo in sorted(truth):
        if args.only.lower() not in photo.lower():
            continue
        saved = predictions / f"{Path(photo).stem}.json"
        if not saved.exists():
            print(f"{photo:16} no saved prediction, run baseline.py first")
            continue
        parsed = json.loads(saved.read_text(encoding="utf-8"))
        fmt = receipt_format(photo, parsed)
        pairs, _ = match_items(parsed, truth[photo])
        row = dict.fromkeys(COLUMNS, 0)
        for item, line in pairs:
            if not (args.all_items or item.get("food", True)):
                continue
            result = await check_item(item, line, fmt, lookups)
            for column in COLUMNS:
                row[column] += result[column]
            if args.verbose:
                print(
                    f"    {item['name'][:18]:18} true {item['code']:14} "
                    f"read {result['read_code'] or '-':14} {result['status']:5} {result['product']}"
                )
        for column in COLUMNS:
            sums[column] += row[column]
        print(f"{photo:16} {fmt:10} " + " ".join(f"{row[c]:6}" for c in COLUMNS))

    n = sums["items"]
    kind = "items" if args.all_items else "food items"
    print()
    print(
        f"{n} {kind}: Donut read {sums['read']} ({pct(sums['read'], n)}), "
        f"code exact on {sums['code']} ({pct(sums['code'], n)})."
    )
    print(
        f"Open Food Facts has {sums['in_off']} ({pct(sums['in_off'], n)}); the right product was "
        f"found for {sums['right']} ({pct(sums['right'], n)}), a wrong one for {sums['wrong']}."
    )
    print(
        f"Usable in the pantry with no name decoding: {sums['usable']} "
        f"({pct(sums['usable'], n)}). With name decoding, up to {pct(sums['read'], n)}."
    )


if __name__ == "__main__":
    asyncio.run(main())
