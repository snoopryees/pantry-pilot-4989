"""Receipt lines -> pantry items: code rebuild, Open Food Facts, name decoding, best-before dates.

Each line's printed code is rebuilt for the store's format (parse_receipt_code) and looked up on
Open Food Facts. Then one LLM call (decode_names) names every line: the product's name when Open
Food Facts has it, else the receipt's own short name. That also says where it's kept and drops
anything that isn't food. FoodKeeper estimates the best-before date.

What needs the user: a name the LLM guessed or couldn't decode ("name"), and food that spoils
within a few days, where the package date beats an estimate ("date").
"""

import asyncio
import logging
import re
from datetime import date, timedelta

import httpx

from app.config import get_settings
from app.models import ReceiptLine, ReceiptResult, Source, Storage
from app.services.foodkeeper import estimate_best_before
from app.services.name_decode import decode_names
from app.services.openfoodfacts import lookup_upc
from app.services.receipt_codes import ReceiptCode, code_format, parse_receipt_code
from app.services.receipt_reader import ReadLine

log = logging.getLogger(__name__)

SPOILS_FAST = "Spoils fast. Add the package date?"
SPOILS_WITHIN = timedelta(days=3)
# Bottle deposits, recycling and environmental fees: priced lines that aren't things you bought.
FEE = re.compile(r"\b(DEPOSIT|CRF|ENVIRO|E-?TOY|FEE|DONATION)\b", re.I)
LOOKUPS_AT_ONCE = 8
LOOKUP_BUDGET_SECONDS = 8.0


async def _products(codes: list[ReceiptCode | None]) -> list[dict | None]:
    settings = get_settings()
    limit = asyncio.Semaphore(LOOKUPS_AT_ONCE)
    async with httpx.AsyncClient(
        timeout=15, headers={"User-Agent": settings.off_user_agent}
    ) as client:

        async def one(code: ReceiptCode | None) -> dict | None:
            if code is None or code.kind != "barcode":
                return None
            async with limit:
                try:
                    return await lookup_upc(code.value, client)
                except Exception as err:  # slow or down: the name decoding still covers it
                    log.warning("Open Food Facts lookup failed for %s: %r", code.value, err)
                    return None

        # One time budget for the whole receipt: Open Food Facts can take 25 s a lookup on a bad
        # day, and a product it doesn't answer for in time is still named by decode_names.
        tasks = [asyncio.create_task(one(code)) for code in codes]
        if not tasks:
            return []
        _, late = await asyncio.wait(tasks, timeout=LOOKUP_BUDGET_SECONDS)
        for task in late:
            task.cancel()
        if late:
            log.warning("Open Food Facts: %d lookups ran out of time", len(late))
        return [None if task in late else task.result() for task in tasks]


async def build_receipt(lines: list[ReadLine], today: date) -> ReceiptResult:
    items = [line for line in lines if (line.name or line.code) and not FEE.search(line.name)]
    # The reader returns item lines only, not the header that names the store, so the codes decide
    # the format: in Walmart Canada's newer form every 12-digit code ends in 0.
    printed = [line.code for line in items if line.code]
    fmt = code_format(printed) if printed else "default"
    codes = [parse_receipt_code(line.code, fmt) if line.code else None for line in items]
    products = await _products(codes)
    decoded = await decode_names(
        [
            (p or {}).get("product_name") or line.name
            for line, p in zip(items, products, strict=True)
        ]
    )

    needs_review: list[ReceiptLine] = []
    matched: list[ReceiptLine] = []
    rows = zip(items, codes, products, decoded, strict=True)
    for i, (line, code, product, guess) in enumerate(rows, 1):
        if guess is not None and not guess.food:
            continue
        storage: Storage = guess.storage if guess else "pantry"
        source: Source = "plu" if code and code.kind == "plu" else "upc"
        upc = code.value if code else None
        review, note = None, ""
        if product:
            name = guess.name if guess else product.get("product_name") or line.name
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
        categories = (product or {}).get("categories_tags")
        best_before = estimate_best_before(today, storage, name=name, categories=categories)
        if review is None and best_before - today <= SPOILS_WITHIN:
            review, note = "date", SPOILS_FAST
        receipt_line = ReceiptLine(
            id=f"r{i}",
            name=name[:1].upper() + name[1:],
            storage=storage,
            best_before=best_before,
            source=source,
            upc=upc,
            note=note,
            review=review,
        )
        (needs_review if review else matched).append(receipt_line)

    return ReceiptResult(
        store="Walmart" if fmt == "walmart_ca" else "",
        purchased_on=today,
        items_read=len(items),
        needs_review=needs_review,
        matched=matched,
    )
