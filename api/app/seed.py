"""Fill an empty pantry with the demo items from web/src/data/mock.js: `python -m app.seed`."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Base, PantryItemRow, SessionLocal, engine

# id, name, storage, days until best-before, note, source, upc
DEMO_ITEMS = [
    ("spinach", "Spinach, bagged", "fridge", 1, "bought Oct 18", "upc", "0681131234567"),
    ("chicken", "Chicken thighs", "fridge", 2, "package date Oct 23", "manual", None),
    ("milk", "Milk 2%, 4 L", "fridge", 4, "opened Oct 20", "upc", "0055872004004"),
    ("tomatoes", "Tomatoes", "pantry", 5, "from haul photo", "detector", None),
    ("bananas", "Bananas", "pantry", 4, "PLU 4011", "plu", None),
    ("yogurt", "Greek yogurt", "fridge", 6, "bought Oct 21", "upc", "0068700011122"),
    ("peas", "Frozen peas", "freezer", 180, "bought Oct 21", "upc", "0059000012345"),
    ("pasta", "Penne pasta", "pantry", 365, "bought Oct 21", "upc", "0064200116435"),
]


def seed(session: Session) -> int:
    """Insert the demo items and return how many were added. Never touches a non-empty pantry."""
    if session.scalar(select(PantryItemRow.id).limit(1)) is not None:
        return 0

    today = date.today()
    session.add_all(
        PantryItemRow(
            id=item_id,
            name=name,
            storage=storage,
            best_before=today + timedelta(days=days),
            note=note,
            source=source,
            upc=upc,
        )
        for item_id, name, storage, days, note, source, upc in DEMO_ITEMS
    )
    session.commit()
    return len(DEMO_ITEMS)


if __name__ == "__main__":
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        added = seed(db)
    print(f"Added {added} demo items." if added else "Pantry already has items, nothing added.")
