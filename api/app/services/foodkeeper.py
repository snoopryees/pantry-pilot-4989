"""Best-before estimates from USDA FoodKeeper shelf-life data.

Data: api/data/foodkeeper.json, from https://catalog.data.gov/dataset/fsis-foodkeeper-data (CC0).
Estimates use the middle of each FoodKeeper range, rounded down to whole days. These are
best-before guidance, never a promise that food is safe.

TODO: apply the household's learned adjustment from "tossed" logs.
"""

import json
import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from app.models import Storage
from app.services.foodtext import words

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "foodkeeper.json"

# Only used when FoodKeeper has no usable number for an item.
DEFAULT_DAYS: dict[Storage, int] = {"fridge": 5, "freezer": 180, "pantry": 30}

INDEFINITE_DAYS = 3650
_UNIT_DAYS = {"hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}
_THEN_DAYS = re.compile(r"then (\d+)(?:\s*-\s*(\d+))?", re.I)
# FoodKeeper tips that mean freezing isn't simple, like "applies to cooked product".
_DONT_SUGGEST_FREEZING = re.compile(
    r"not recommended|no benefit|not necessary|freeze damage|applies to|blanch", re.I
)

# "DOP" columns count from the date of purchase, so they are tried first.
_UNOPENED: dict[Storage, tuple[str, ...]] = {
    "fridge": ("DOP_Refrigerate", "Refrigerate"),
    "freezer": ("DOP_Freeze", "Freeze"),
    "pantry": ("DOP_Pantry", "Pantry"),
}
_OPENED: dict[Storage, tuple[str, ...]] = {
    "fridge": ("Refrigerate_After_Opening",),
    "pantry": ("Pantry_After_Opening",),
    "freezer": (),
}

_STOP_WORDS = set(words("a and as commercial commercially etc in of or product such the with"))
_NAME_SEPARATOR = re.compile(r"[,/]| or | and ")
_BABY_FOOD_CATEGORY = 1
_TOO_BROAD = {"Base", "Leftovers", "Retort pouches or boxes"}
# A product with one of these is a different food unless the item's name says so too.
_QUALIFIERS = set(
    words("canned cooked dried dry frozen homemade instant jarred pickled powdered roasted smoked")
    + words("shelf shredded stable uncooked")
)
_EXAMPLES = re.compile(r"\betc\b", re.I)
_CANNED = frozenset(words("canned tinned"))
_CANNED_GOODS = frozenset(words("canned goods"))  # the name of FoodKeeper's two canned goods
# Where an item is kept already tells us these, even if its name doesn't say so.
_IMPLIED_BY_STORAGE: dict[Storage, frozenset[str]] = {
    "fridge": frozenset(),
    "freezer": frozenset(words("frozen")),
    "pantry": frozenset(words("shelf stable")),
}
# Keywords too general to identify a food by themselves.
_GENERIC_KEYWORDS = set(
    words(
        "bag bar black blue bottle bottled box brown can canned carton cold commercial "
        "commercially cooked cream crispy cut dish dried drink dry fat food fresh frozen fruit "
        "good green ground half "
        "heavy home hot jar juice large leaf leg light loin low meat milk mix natural oil pack "
        "package packaged piece plain powder product raw red rib roast roll salad sauce seed "
        "shell slice sliced small snack soft solid spring stable store sweet table vegetable "
        "white whole yellow"
    )
)


class ShelfLife(NamedTuple):
    product: str
    days: int | None
    needs_package_date: bool = False


class _Product(NamedTuple):
    id: int
    row: dict
    label: str
    names: list[frozenset[str]]
    subtitle: frozenset[str]
    keywords: list[frozenset[str]]
    # A subtitle ending in "etc." lists examples ("shredded; cheddar, mozzarella, etc."), so an
    # item that names none of them can still be this product; "(parmesan; shredded)" can't.
    examples: bool = False


def _word_set(text: str) -> frozenset[str]:
    return frozenset(word for word in words(text) if word not in _STOP_WORDS)


@lru_cache
def _products() -> list[_Product]:
    with DATA_PATH.open(encoding="utf-8-sig") as file:
        sheets = {sheet["name"]: sheet["data"] for sheet in json.load(file)["sheets"]}

    products = []
    for cells in sheets["Product"]:
        row = {key: value for cell in cells for key, value in cell.items()}
        name = str(row["Name"]).strip()
        if row["Category_ID"] == _BABY_FOOD_CATEGORY or name in _TOO_BROAD:
            continue
        subtitle = row.get("Name_subtitle") or ""
        first, *others = [_word_set(part) for part in _NAME_SEPARATOR.split(name)]
        products.append(
            _Product(
                id=int(row["ID"]),
                row=row,
                label=f"{name} ({subtitle})" if subtitle else name,
                names=[first, *(part for part in others if not part <= _GENERIC_KEYWORDS)],
                subtitle=_word_set(subtitle),
                keywords=[_word_set(part) for part in str(row.get("Keywords") or "").split(",")],
                examples=bool(_EXAMPLES.search(subtitle)),
            )
        )
    return products


def _metric(row: dict, prefix: str) -> str | None:
    metric = row.get(f"{prefix}_Metric")
    return metric.strip() if isinstance(metric, str) and metric.strip() else None


def _days(row: dict, prefix: str) -> int | None:
    metric = _metric(row, prefix)
    if metric is None:
        return None
    if metric == "Indefinitely":
        return INDEFINITE_DAYS
    per_unit = _UNIT_DAYS.get(metric.lower().removesuffix("s"))
    amounts = [v for v in (row.get(f"{prefix}_Min"), row.get(f"{prefix}_Max")) if _is_number(v)]
    if per_unit is None or not amounts:
        return None
    return int(sum(amounts) / len(amounts) * per_unit)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float)


def _ripe_days(row: dict) -> int | None:
    """Counter-ripened fruit: use its stated days, or its time once ripe in the fridge."""
    match = _THEN_DAYS.search(str(row.get("Pantry_tips") or ""))
    if match is None:
        return _days(row, "Refrigerate")
    return (int(match[1]) + int(match[2] or match[1])) // 2


def _guidance(product: _Product, storage: Storage, opened: bool) -> ShelfLife | None:
    """What FoodKeeper says for this storage, or None if it doesn't cover it."""
    row = product.row
    if opened:
        for prefix in _OPENED[storage]:
            if (days := _days(row, prefix)) is not None:
                return ShelfLife(product.label, days)

    metrics = []
    for prefix in _UNOPENED[storage]:
        if (days := _days(row, prefix)) is not None:
            return ShelfLife(product.label, max(1, days // 2) if opened else days)
        if metric := _metric(row, prefix):
            metrics.append(metric)

    if not metrics:
        return None
    if "When Ripe" in metrics and (days := _ripe_days(row)) is not None:
        return ShelfLife(product.label, days)
    return ShelfLife(product.label, None, needs_package_date="Package use-by date" in metrics)


def _score(product: _Product, query: frozenset[str], implied: frozenset[str]) -> int | None:
    """Higher is better. None means this product doesn't describe the item at all."""
    names = [n for n in product.names if n and n <= query]
    keywords = [k for k in product.keywords if k and k <= query and not k <= _GENERIC_KEYWORDS]
    explained = frozenset().union(*names, *keywords)
    name_words = frozenset().union(*product.names)
    # "Coffee" alone must not match "Coffee creamer" through its keywords.
    if not explained or (not names and explained <= name_words):
        return None

    known = query | implied
    unmet = (_QUALIFIERS & (product.subtitle | name_words)) - known
    # Found only through a keyword, and it's a different kind of food: "Barbecue chips" matched
    # the homemade muffin through its "chocolate chip" keyword and got 5 days.
    if not names and unmet:
        return None
    return (
        30 * len(explained)
        + (20 if names else 0)
        + 5 * len((product.subtitle & known) - _GENERIC_KEYWORDS)
        - (0 if product.examples else len(product.subtitle - known))
        - 40 * len(unmet)
    )


def _best_match(
    query: frozenset[str], storage: Storage, opened: bool
) -> tuple[_Product, ShelfLife] | None:
    scored = []
    for product in _products():
        score = _score(product, query, _IMPLIED_BY_STORAGE[storage])
        if score is not None and (life := _guidance(product, storage, opened)):
            scored.append((-score, product.id, product, life))
    return min(scored)[2:] if scored else None


def _is_canned(product: _Product) -> bool:
    return bool(_CANNED & (frozenset().union(*product.names, *product.keywords) | product.subtitle))


def _canned_goods(query: frozenset[str], opened: bool) -> tuple[_Product, ShelfLife] | None:
    """FoodKeeper's low- or high-acid canned goods, whichever's examples the item's name shares
    more words with ("canned corn" is low acid, "canned tomatoes" high). With no clue, the
    shorter time (high acid), as best-before guidance should err early."""
    found = []
    for product in _products():
        if product.names[0] == _CANNED_GOODS and (life := _guidance(product, "pantry", opened)):
            found.append((-len(product.subtitle & query), life.days or 0, product, life))
    return min(found)[2:] if found else None


def _find(
    name: str, storage: Storage, opened: bool, categories: list[str] | None
) -> tuple[_Product, ShelfLife] | None:
    """Match by name, then by Open Food Facts categories, most specific first."""
    if not DATA_PATH.exists():
        return None
    query = _word_set(name)
    match = _best_match(query, storage, opened)
    if storage == "pantry" and query & _CANNED and not (match and _is_canned(match[0])):
        # "Canned corn" matched corn tortillas and "canned beans" coffee beans: it's the can that
        # sets how long these keep, so use FoodKeeper's canned goods.
        match = _canned_goods(query, opened) or match
    if match:
        return match
    for tag in reversed(categories or []):
        if match := _best_match(_word_set(tag.partition(":")[2] or tag), storage, opened):
            return match
    return None


def lookup_shelf_life(
    name: str,
    storage: Storage,
    opened: bool = False,
    categories: list[str] | None = None,
) -> ShelfLife | None:
    """FoodKeeper's guidance for this item in this storage, or None if it isn't covered."""
    match = _find(name, storage, opened, categories)
    return match[1] if match else None


def freezer_days(name: str, storage: Storage) -> int | None:
    """How long this item keeps if frozen, or None unless freezing it is a plain yes."""
    match = _find(name, storage, False, None)
    if match is None:
        return None
    product = match[0]
    tips = f"{product.row.get('Freeze_Tips') or ''} {product.row.get('DOP_Freeze_Tips') or ''}"
    if _DONT_SUGGEST_FREEZING.search(tips):
        return None
    life = _guidance(product, "freezer", False)
    if life is None or life.days is None or life.days >= INDEFINITE_DAYS:
        return None
    return life.days


def thawed_days(name: str) -> int:
    """How long this item keeps in the fridge after thawing."""
    match = _find(name, "freezer", False, None)
    if match is not None and (days := _days(match[0].row, "Refrigerate_After_Thawing")) is not None:
        return days
    life = lookup_shelf_life(name, "fridge")
    return life.days if life is not None and life.days is not None else DEFAULT_DAYS["fridge"]


def estimate_best_before(
    purchased: date,
    storage: Storage,
    opened: bool = False,
    package_date: date | None = None,
    name: str | None = None,
    categories: list[str] | None = None,
) -> date:
    """Package date wins when the user gives one; otherwise purchase date + shelf life."""
    if package_date is not None:
        return package_date
    life = lookup_shelf_life(name, storage, opened, categories) if name else None
    if life is not None and life.days is not None:
        return purchased + timedelta(days=life.days)
    days = DEFAULT_DAYS[storage]
    if opened:
        days = max(1, days // 2)
    return purchased + timedelta(days=days)
