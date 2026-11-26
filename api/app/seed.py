"""Fill a user's empty pantry with the demo items from web/src/data/mock.js.

    python -m app.seed --user you@example.com    (or the user's id from Supabase)
    python -m app.seed --user you@example.com --reset

The user must have signed up in the app first. --reset first takes everything out of that pantry
(marked removed, as tossing does, so the rows stay) and closes any receipt still waiting for
review, so a rehearsed demo can start again from the demo items.
"""

import argparse
import re
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.db import PantryItemRow, ReceiptScanRow, SessionLocal

# name, storage, days until best-before, note, source, upc, (how much is left, unit). In a note,
# {-N} is the date N days ago and {+N} the date N days ahead, so the notes match the dates whenever
# the pantry is seeded (a fixed "bought Oct 18" on spinach with 1 day left looked wrong a month
# later).
DEMO_ITEMS = [
    ("Spinach, bagged", "fridge", 1, "bought {-4}", "upc", "0681131234567", (312, "g")),
    ("Chicken thighs", "fridge", 2, "package date {+2}", "manual", None, (1200, "g")),
    ("Milk 2%, 4 L", "fridge", 4, "opened {-3}", "upc", "0055872004004", (3000, "ml")),
    ("Tomatoes", "pantry", 5, "from haul photo", "detector", None, (4, "count")),
    ("Bananas", "pantry", 4, "PLU 4011", "plu", None, (6, "count")),
    ("Greek yogurt", "fridge", 6, "bought {-3}", "upc", "0068700011122", (750, "g")),
    ("Frozen peas", "freezer", 180, "bought {-3}", "upc", "0059000012345", (750, "g")),
    ("Penne pasta", "pantry", 365, "bought {-3}", "upc", "0064200116435", (900, "g")),
]
_DAYS_FROM_TODAY = re.compile(r"\{([+-]\d+)\}")


def _note(template: str, today: date) -> str:
    """A note with its dates filled in: "bought {-4}" is "bought Nov 20" on Nov 24."""

    def fill(found: re.Match) -> str:
        day = today + timedelta(days=int(found[1]))
        return f"{day:%b} {day.day}"

    return _DAYS_FROM_TODAY.sub(fill, template)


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
            note=_note(note, today),
            source=source,
            upc=upc,
            quantity=amount[0],
            unit=amount[1],
        )
        for name, storage, days, note, source, upc, amount in DEMO_ITEMS
    )
    session.commit()
    return len(DEMO_ITEMS)


def reset(session: Session, user_id: str) -> int:
    """Take every item out of one pantry (removed_at set, rows kept) and resolve the user's
    receipts still waiting for review. Returns how many items were taken out."""
    now = datetime.now(UTC)
    removed = session.execute(
        update(PantryItemRow)
        .where(PantryItemRow.user_id == user_id, PantryItemRow.removed_at.is_(None))
        .values(removed_at=now)
    ).rowcount
    session.execute(
        update(ReceiptScanRow)
        .where(ReceiptScanRow.user_id == user_id, ReceiptScanRow.resolved_at.is_(None))
        .values(resolved_at=now)
    )
    session.commit()
    return removed


def find_user_id(session: Session, user: str) -> str | None:
    """Turn an email into a Supabase user id. Anything without an @ is taken as the id itself."""
    if "@" not in user:
        return user
    query = text("select id::text from auth.users where lower(email) = lower(:email)")
    return session.scalar(query, {"email": user})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", required=True, help="email or Supabase user id")
    parser.add_argument(
        "--reset", action="store_true", help="take out every item first, then add the demo items"
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        user_id = find_user_id(db, args.user)
        if user_id is None:
            raise SystemExit(f"No account for {args.user}. Sign up in the app first.")
        if args.reset:
            print(f"Took out {reset(db, user_id)} items.")
        added = seed(db, user_id)
    print(f"Added {added} demo items." if added else "That pantry already has items.")


if __name__ == "__main__":
    main()
