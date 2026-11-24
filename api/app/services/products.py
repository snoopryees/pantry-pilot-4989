"""A barcode scanned in the app -> one product to add to the pantry.

The code is looked up like a receipt's barcodes (receipt_pipeline.fetch_answers: answers kept in
the database, Open Food Facts retried on 429, a time budget), and FoodKeeper estimates the
best-before date for each place it could be kept. There's no LLM step: the product's own name is
good enough for one item, and the user checks it in the form anyway.
"""

import re
from datetime import date

from sqlalchemy.orm import Session, sessionmaker

from app.models import ProductLookup, Storage, StorageEstimates
from app.services.foodkeeper import estimate_best_before, lookup_shelf_life
from app.services.openfoodfacts import product_name
from app.services.receipt_pipeline import fetch_answers, package_amount

STORAGES: tuple[Storage, ...] = ("fridge", "freezer", "pantry")
# One item, with someone waiting: a little more time per try than a receipt's round gets
# (fetch_answers asks a second time when Open Food Facts sends an error page or is too slow).
BUDGET_SECONDS = 10.0

# Open Food Facts categories of food that's sold chilled. Exact tags, because a looser match
# ("milk") would put milk chocolate in the fridge.
FRIDGE_CATEGORIES = frozenset(
    f"en:{tag}"
    for tag in (
        "dairies cheeses yogurts milks fresh-milks butters creams fresh-creams eggs meats "
        "fresh-meats prepared-meats poultries hams sausages fishes seafood fresh-foods "
        "refrigerated-foods chilled-foods tofu hummus fresh-pasta"
    ).split()
)


def _check_digit_ok(code: str) -> bool:
    """GS1 check digit (EAN-8, UPC-A, EAN-13): weights 3, 1, 3, … from the right, before it."""
    body, check = code[:-1], int(code[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (-total) % 10 == check


def scanned_barcode(code: str) -> str | None:
    """The code to look up for a scanned EAN-13, UPC-A or EAN-8, or None if it isn't one.

    UPC-A is padded to 13 digits, like the receipt pipeline does, so both share cached answers.
    The browser expands UPC-E to UPC-A before asking.
    """
    if not re.fullmatch(r"\d{8}|\d{12,14}", code) or not _check_digit_ok(code):
        return None
    if len(code) == 14:  # a GTIN-14 for one item starts with 0 and is an EAN-13 inside
        return code[1:] if code.startswith("0") else None
    return code.zfill(13) if len(code) == 12 else code


def _categories(product: dict | None) -> list[str]:
    return list((product or {}).get("categories_tags") or [])


def guess_storage(name: str, categories: list[str]) -> Storage:
    """Where a packaged product is kept until opened. The user can change it in the form."""
    if any("frozen" in tag for tag in categories):
        return "freezer"
    if any("canned" in tag for tag in categories):
        return "pantry"
    if FRIDGE_CATEGORIES.intersection(categories):
        return "fridge"
    if lookup_shelf_life(name, "pantry", categories=categories) is not None:
        return "pantry"
    if lookup_shelf_life(name, "fridge", categories=categories) is not None:
        return "fridge"
    return "pantry"


async def look_up_product(
    code: str, today: date, factory: sessionmaker[Session] | None = None
) -> ProductLookup:
    """`code` must already be a scanned_barcode. Never raises: a product Open Food Facts doesn't
    have comes back as found=False, and one it didn't answer for also has unavailable=True."""
    answers = await fetch_answers([code], factory, budget=BUDGET_SECONDS)
    product = answers.get(code)
    name = product_name(product)
    categories = _categories(product)
    if not name:
        estimates = {s: estimate_best_before(today, s) for s in STORAGES}
        return ProductLookup(
            code=code,
            found=False,
            unavailable=code not in answers,
            best_before=estimates["pantry"],
            estimates=StorageEstimates(**estimates),
        )
    storage = guess_storage(name, categories)
    estimates = {
        s: estimate_best_before(today, s, name=name, categories=categories) for s in STORAGES
    }
    amount = package_amount(product.get("quantity"))
    brand = (product.get("brands") or "").split(",")[0].strip()
    return ProductLookup(
        code=code,
        found=True,
        name=name[:1].upper() + name[1:],
        brand=brand,
        quantity=amount[0] if amount else None,
        unit=amount[1] if amount else None,
        storage=storage,
        best_before=estimates[storage],
        estimates=StorageEstimates(**estimates),
    )
