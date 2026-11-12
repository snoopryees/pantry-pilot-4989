"""Fill a user's empty pantry with the demo items from web/src/data/mock.js.

    python -m app.seed --user you@example.com    (or the user's id from Supabase)

The user must have signed up in the app first.
"""

import argparse
from datetime import date, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import PantryItemRow, SessionLocal

# name, storage, days until best-before, note, source, upc
DEMO_ITEMS = [
    ("Spinach, bagged", "fridge", 1, "bought Oct 18", "upc", "0681131234567"),
    ("Chicken thighs", "fridge", 2, "package date Oct 23", "manual", None),
    ("Milk 2%, 4 L", "fridge", 4, "opened Oct 20", "upc", "0055872004004"),
    ("Tomatoes", "pantry", 5, "from haul photo", "detector", None),
    ("Bananas", "pantry", 4, "PLU 4011", "plu", None),
    ("Greek yogurt", "fridge", 6, "bought Oct 21", "upc", "0068700011122"),
    ("Frozen peas", "freezer", 180, "bought Oct 21", "upc", "0059000012345"),
    ("Penne pasta", "pantry", 365, "bought Oct 21", "upc", "0064200116435"),
]


def seed(session: Session, user_id: str) -> int:
    """Add the demo items for one user and return how many were added.

    Never touches a pantry that still has items in it (used and tossed ones don't count).
    """
    has_items = (
        select(PantryItemRow.id)
        .where(PantryItemRow.user_id == user_id, PantryItemRow.removed_at.is_(None))
        .limit(1)
    )
    if session.scalar(has_items) is not None:
        return 0

    today = date.today()
    session.add_all(
        PantryItemRow(
            user_id=user_id,
            name=name,
            storage=storage,
            best_before=today + timedelta(days=days),
            note=note,
            source=source,
            upc=upc,
        )
        for name, storage, days, note, source, upc in DEMO_ITEMS
    )
    session.commit()
    return len(DEMO_ITEMS)


def find_user_id(session: Session, user: str) -> str | None:
    """Turn an email into a Supabase user id. Anything without an @ is taken as the id itself."""
    if "@" not in user:
        return user
    query = text("select id::text from auth.users where lower(email) = lower(:email)")
    return session.scalar(query, {"email": user})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", required=True, help="email or Supabase user id")
    args = parser.parse_args()

    with SessionLocal() as db:
        user_id = find_user_id(db, args.user)
        if user_id is None:
            raise SystemExit(f"No account for {args.user}. Sign up in the app first.")
        added = seed(db, user_id)
    print(f"Added {added} demo items." if added else "That pantry already has items.")


if __name__ == "__main__":
    main()
