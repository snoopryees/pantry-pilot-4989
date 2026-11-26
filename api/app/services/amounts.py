"""How much of a pantry item there is, read from what's already known about it.

New items get their amount where they're added (a receipt's weight or package size, a haul
photo's count). These fill the gaps: an amount written in the name ("Milk 2%, 4 L", "Large eggs,
12"), and a loose item's count from its note ("3 from haul photo").
"""

import re

from app.models import Unit
from app.services.receipt_pipeline import package_amount

# A count at the end of a name or as a pack size: "Large eggs, 12", "Water 24 pack", "12 ct".
_COUNT = re.compile(
    r"(?:,\s*(\d{1,3})\s*$)|(?:\b(\d{1,3})\s*(?:pack|pk|ct|count|pcs|pieces)\b)", re.I
)
_DOZEN = re.compile(r"\bdozen\b", re.I)
_HAUL_NOTE = re.compile(r"^(?:(\d+) )?from haul photo", re.I)


def amount_from_name(name: str) -> tuple[float, Unit] | None:
    """The amount a name gives: a weight or volume ("4 L" -> 4000 ml), else a count ("12")."""
    if size := package_amount(name):
        return size
    if found := _COUNT.search(name):
        n = int(found[1] or found[2])
        return (n, "count") if n > 0 else None
    if _DOZEN.search(name):
        return (12, "count")
    return None


def amount_from_haul_note(note: str) -> tuple[float, Unit] | None:
    """A loose item's count from its note: "3 from haul photo" -> 3, "from haul photo" -> 1."""
    found = _HAUL_NOTE.match(note or "")
    if not found:
        return None
    return (int(found[1] or 1), "count")
