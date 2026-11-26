"""Receipt lines -> pantry items: code rebuild, Open Food Facts, name decoding, best-before dates.

Each line's printed code is rebuilt for the store's format (parse_receipt_code) and looked up on
Open Food Facts. Then one LLM call (decode_names) names every line: the product's name when Open
Food Facts has it, else the receipt's own short name. That also says where it's kept and drops
anything that isn't food. FoodKeeper estimates the best-before date.

What needs the user: a name the LLM guessed or couldn't decode ("name"), and food that spoils
within a few days, where the package date beats an estimate ("date").
"""

import asyncio
import json
import logging
import re
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.models import ReceiptLine, ReceiptResult, Source, Storage, Unit
from app.services import product_cache
from app.services.foodkeeper import estimate_best_before
from app.services.name_decode import decode_names
from app.services.openfoodfacts import lookup_upc, product_name
from app.services.receipt_codes import ReceiptCode, code_format, parse_receipt_code
from app.services.receipt_reader import ReadLine

log = logging.getLogger(__name__)

SPOILS_FAST = "Spoils fast. Add the package date?"
SPOILS_WITHIN = timedelta(days=3)
# Bottle deposits, recycling and environmental fees: priced lines that aren't things you bought.
FEE = re.compile(r"\b(DEPOSIT|CRF|ENVIRO|E-?TOY|FEE|DONATION)\b", re.I)
# Tax lines the reader let through, also with "GST/HST" glued into one word ("GSTZHST"). The
# reader drops them itself (try_cord_v2.NOT_ITEM), but a Space published before that fix doesn't.
TAX = re.compile(r"\b[GPHQ]ST(?:\W?[A-Z]?[GPHQ]ST)?\b", re.I)
JUNK_PRICE = 0.25  # an unreadable line this cheap is a deposit or fee, not food
FULL_CODE_DIGITS = 12  # UPC-A as Walmart prints it
LOOKUPS_AT_ONCE = 8
# Each round of lookups has its own time budget, and barcodes Open Food Facts didn't answer for
# (an error page, too slow) are asked once more. Receipts are read in the background, so the
# extra seconds don't keep anyone waiting.
LOOKUP_BUDGET_SECONDS = 8.0
LOOKUP_TRIES = 2
# A printed date older than this is a misread (or an old receipt): count from today instead.
OLDEST_RECEIPT = timedelta(days=60)
PLU_PATH = Path(__file__).resolve().parents[2] / "data" / "plu.json"


@cache
def _plu_table() -> dict[str, tuple[str, Storage]]:
    codes = json.loads(PLU_PATH.read_text(encoding="utf-8"))["codes"]
    return {code: (name, storage) for code, (name, storage) in codes.items()}


def plu_produce(code: str) -> tuple[str, Storage] | None:
    """(name, storage) for a produce PLU ("4072" -> russet potatoes), organic ("94072") too."""
    table = _plu_table()
    if len(code) == 5 and code.startswith("9"):
        code = code[1:]
    return table.get(code)


_FROZEN_NAME = re.compile(r"\bfrozen\b", re.I)
_KG = re.compile(r"(\d+[.,]\d+)\s*kg", re.I)
WEIGHT_PRICE_SLACK = 0.02  # tills round kg × $/kg their own way (0.249 × 13.19 printed as 3.29)


def weighed_grams(line: ReadLine) -> float | None:
    """Grams bought on a weighed line, when its weight checks out: kg × $/kg must give the price
    (within a couple of cents). A misread digit fails that, and no amount beats a wrong one."""
    found = _KG.search(line.weight)
    try:
        kg = float(found[1].replace(",", ".")) if found else None
        per_kg = float(line.unit_price.replace("$", ""))
    except ValueError:
        return None
    if kg is None or abs(kg * per_kg - _price(line)) > WEIGHT_PRICE_SLACK:
        return None
    return round(kg * 1000)


# Open Food Facts' package size: "675 g", "1.89 L", "12 oz", "6 x 355 mL", "454 g (1 lb)".
_SIZE = re.compile(
    r"(?:(\d+)\s*[x×]\s*)?(\d+(?:[.,]\d+)?)\s*(kg|mg|g|ml|cl|dl|lbs?|l|fl\.?\s*oz|oz)(?![a-z])",
    re.I,
)
_PER_UNIT: dict[str, tuple[float, Unit]] = {
    "kg": (1000, "g"),
    "g": (1, "g"),
    "mg": (0.001, "g"),
    "lb": (453.592, "g"),
    "lbs": (453.592, "g"),
    "oz": (28.3495, "g"),
    "l": (1000, "ml"),
    "dl": (100, "ml"),
    "cl": (10, "ml"),
    "ml": (1, "ml"),
    "floz": (29.5735, "ml"),
}


def package_amount(size: str | None) -> tuple[float, Unit] | None:
    """A packaged product's amount from its Open Food Facts size, in g or ml, or None when the
    size isn't a weight or volume ("12 eggs", "Family size")."""
    found = _SIZE.search(size or "")
    if not found:
        return None
    per, unit = _PER_UNIT[re.sub(r"[\s.]", "", found[3].lower())]
    amount = int(found[1] or 1) * float(found[2].replace(",", ".")) * per
    return (round(amount), unit) if amount >= 1 else None


def purchase_date(printed: date | None, today: date) -> date:
    """The receipt's own date when it's believable, else today."""
    if printed and today - OLDEST_RECEIPT <= printed <= today:
        return printed
    return today


_UNANSWERED = object()  # a lookup that failed or ran out of time: not an answer to keep


async def _fetch(barcodes: list[str], budget: float) -> dict[str, dict | None]:
    """One round of Open Food Facts lookups, a few at a time, within `budget` seconds. Only the
    barcodes that got an answer are in the result."""
    settings = get_settings()
    limit = asyncio.Semaphore(LOOKUPS_AT_ONCE)
    async with httpx.AsyncClient(
        timeout=15, headers={"User-Agent": settings.off_user_agent}
    ) as client:

        async def one(barcode: str) -> dict | None | object:
            async with limit:
                try:
                    return await lookup_upc(barcode, client)
                except Exception as err:  # slow or down: the name decoding still covers it
                    log.warning("Open Food Facts lookup failed for %s: %r", barcode, err)
                    return _UNANSWERED

        tasks = {barcode: asyncio.create_task(one(barcode)) for barcode in barcodes}
        _, late = await asyncio.wait(tasks.values(), timeout=budget)
        for task in late:
            task.cancel()
        if late:
            log.warning("Open Food Facts: %d lookups ran out of time", len(late))
        return {
            barcode: task.result()
            for barcode, task in tasks.items()
            if task not in late and task.result() is not _UNANSWERED
        }


async def fetch_answers(
    barcodes: list[str],
    factory: sessionmaker[Session] | None = None,
    budget: float | None = None,
    tries: int | None = None,
) -> dict[str, dict | None]:
    """Open Food Facts' answers for these barcodes: a product, or None when it doesn't have it.
    A barcode that got no answer (an error page, out of time) is asked again, up to `tries`
    rounds of `budget` seconds each (LOOKUP_TRIES, LOOKUP_BUDGET_SECONDS), then left out.
    With a session factory, answers saved in the database (product_cache) are used first and
    new ones are saved."""
    barcodes = list(dict.fromkeys(barcodes))
    known = product_cache.load(factory, barcodes) if factory else {}
    for _ in range(tries or LOOKUP_TRIES):
        missing = [barcode for barcode in barcodes if barcode not in known]
        if not missing:
            break
        fetched = await _fetch(missing, budget or LOOKUP_BUDGET_SECONDS)
        if factory:
            product_cache.save(factory, fetched)
        known |= fetched
    return known


async def lookup_products(
    codes: list[ReceiptCode | None], factory: sessionmaker[Session] | None = None
) -> list[dict | None]:
    """Each line's Open Food Facts product, or None (not on Open Food Facts, or no answer)."""
    barcodes = [c.value for c in codes if c and c.kind == "barcode"]
    known = await fetch_answers(barcodes, factory)
    return [known.get(c.value) if c and c.kind == "barcode" else None for c in codes]


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]+", text.lower()) if len(word) >= 3}


def _plausible(line: ReadLine, product: dict) -> bool:
    """A misread digit can turn a code into a different real product, and Walmart's missing
    check digit doesn't catch it. Trust the match when the code was printed at its full 12
    digits, or when the product's name shares a word with the receipt's."""
    if len(re.sub(r"\D", "", line.code)) == FULL_CODE_DIGITS:
        return True
    if _words(line.name) & _words(product_name(product)):
        return True
    log.info("ignoring Open Food Facts match %r for %r: code misread?", product, line.name)
    return False


def _describe(line: ReadLine, product: dict | None) -> str:
    """What the LLM names a line from: the receipt's own name, plus Open Food Facts' product
    name and brand when there is one. Either alone misleads: "Batonnets (Becel)" alone came back
    as breadsticks, "BECEL STICKS" makes it margarine."""
    if not product or not product_name(product):
        return line.name
    brand = f" ({product['brands'].split(',')[0].strip()})" if product.get("brands") else ""
    return f"{line.name} — {product_name(product)}{brand}"


def _categorised(product: dict | None, word: str) -> bool:
    return any(word in tag for tag in (product or {}).get("categories_tags") or [])


def _price(line: ReadLine) -> float:
    try:
        return float(line.price.replace("$", ""))
    except ValueError:
        return float("inf")  # no readable price: never treated as junk for being cheap


async def build_receipt(
    lines: list[ReadLine],
    today: date,
    factory: sessionmaker[Session] | None = None,
    purchased_on: date | None = None,
    items_printed: int | None = None,
) -> ReceiptResult:
    """`factory` (a database session factory) keeps Open Food Facts answers between receipts.
    `purchased_on` is the date read off the receipt; best-before dates count from it.
    `items_printed` is the item count printed on it, to compare with the lines read."""
    bought = purchase_date(purchased_on, today)
    items = [
        line
        for line in lines
        if (line.name or line.code) and not FEE.search(line.name) and not TAX.search(line.name)
    ]
    # The reader returns item lines only, not the header that names the store, so the codes decide
    # the format: in Walmart Canada's newer form every 12-digit code ends in 0.
    printed = [line.code for line in items if line.code]
    fmt = code_format(printed) if printed else "default"
    if fmt == "walmart_ca":
        # Every Walmart item line has a code, so a line without one is footer or payment text
        # read as a line ("*Pin Verified 06:17").
        items = [line for line in items if line.code]
    codes = [parse_receipt_code(line.code, fmt) if line.code else None for line in items]
    products = [
        product if product and _plausible(line, product) else None
        for line, product in zip(items, await lookup_products(codes, factory), strict=True)
    ]
    decoded = await decode_names(
        [_describe(line, p) for line, p in zip(items, products, strict=True)]
    )

    needs_review: list[ReceiptLine] = []
    matched: list[ReceiptLine] = []
    rows = zip(items, codes, products, decoded, strict=True)
    for i, (line, code, product, guess) in enumerate(rows, 1):
        if guess is not None and not guess.food:
            continue
        if product is None and guess is None and _price(line) <= JUNK_PRICE:
            continue  # a few cents and unreadable: a misread deposit or fee line (BC IMPPOSIT)
        storage: Storage = guess.storage if guess else "pantry"
        if _categorised(product, "frozen"):
            storage = "freezer"  # sold frozen: an LLM guess of "pantry" is wrong for these
        elif _categorised(product, "canned"):
            storage = "pantry"  # a can keeps on the shelf until it's opened
        source: Source = "plu" if code and code.kind == "plu" else "upc"
        upc = code.value if code else None
        produce = plu_produce(code.value) if source == "plu" else None
        review, note = None, ""
        if produce:
            name, storage = produce  # a known PLU names itself; no guessing
        elif product:
            name = guess.name if guess else product_name(product) or line.name
        elif guess:
            name = guess.name
            if source != "plu":  # produce names are plain already; the rest is a guess
                review, note = "name", f'Read as "{line.name}". Check the name.'
        else:
            name = line.name or "Unknown item"
            review = "name"
            note = (
                f"Code {upc} not in Open Food Facts"
                if code and code.kind == "barcode"
                else "Couldn't tell what this is"
            )
        if _FROZEN_NAME.search(name):
            storage = "freezer"  # the LLM named "GV CORN" frozen corn but kept it in the pantry
        categories = (product or {}).get("categories_tags")
        best_before = estimate_best_before(bought, storage, name=name, categories=categories)
        if review is None and best_before - today <= SPOILS_WITHIN:
            review, note = "date", SPOILS_FAST
        # The weight printed on a weighed line, else the package size of a known product, else
        # the LLM's usual amount for the name (Open Food Facts has no size for about half of
        # the products it knows), so "how much is left" starts filled in.
        grams = weighed_grams(line)
        size = (product or {}).get("quantity")
        amount = (grams, "g") if grams is not None else package_amount(size)
        if amount is None and guess is not None:
            amount = guess.amount
        receipt_line = ReceiptLine(
            id=f"r{i}",
            name=name[:1].upper() + name[1:],
            storage=storage,
            best_before=best_before,
            source=source,
            upc=upc,
            note=note,
            review=review,
            quantity=amount[0] if amount else None,
            unit=amount[1] if amount else None,
        )
        (needs_review if review else matched).append(receipt_line)

    return ReceiptResult(
        store="Walmart" if fmt == "walmart_ca" else "",
        purchased_on=bought,
        date_read=purchased_on is not None and bought == purchased_on,
        items_read=len(items),
        items_printed=items_printed,
        needs_review=needs_review,
        matched=matched,
    )
