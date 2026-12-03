"""Reset the presentation demo accounts to the 23-item demo pantry, dated from today.

    python -m app.reseed_demo                                 (every account in DEMO_ACCOUNTS)
    python -m app.reseed_demo pantrypilotdemo@example.com     (just these)

For each account it takes everything out of the pantry (app.seed.reset: rows kept with removed_at
set, waiting receipt scans resolved), adds the 8 seed items plus EXTRA_ITEMS, so Sticky Chicken,
Thai drumsticks and Spanish chicken need nothing bought, and saves the demo preferences, which
also marks the account as onboarded. The account must already exist (sign up in the app first).

Best-before dates count from the day it runs, so run it the morning of the demo. Don't use
`app.seed --reset` on these accounts: that brings them back to only the 8 seed items.
"""

import sys
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db import PantryItemRow, SessionLocal, UserPreferencesRow
from app.seed import _note, find_user_id, reset, seed

DEMO_ACCOUNTS = [
    "pantrypilotdemo@example.com",  # live demo
    "pantrypilot.demo5@example.com",  # earlier live demo account
    "pantrypilot.video@example.com",  # video recording
]

# Added on top of app.seed.DEMO_ITEMS, in the same shape: name, storage, days until best-before,
# note ({-N} is N days ago, {+N} N days ahead), source, upc, (how much is left, unit).
EXTRA_ITEMS = [
    ("Chicken drumsticks", "fridge", 1, "package date {+1}", "manual", None, (1000, "g")),
    ("Soy sauce", "pantry", 365, "bought {-10}", "manual", None, (500, "ml")),
    ("Honey", "pantry", 720, "bought {-10}", "manual", None, (500, "g")),
    ("Olive oil", "pantry", 540, "bought {-10}", "manual", None, (1000, "ml")),
    ("Tomato puree", "pantry", 365, "bought {-3}", "manual", None, (156, "ml")),
    ("Dijon mustard", "fridge", 180, "opened {-5}", "manual", None, (250, "ml")),
    ("Sweet chilli sauce", "pantry", 365, "bought {-3}", "manual", None, (350, "ml")),
    ("Oranges", "pantry", 10, "bought {-3}", "manual", None, (4, "count")),
    ("Garlic", "pantry", 30, "bought {-3}", "manual", None, (2, "count")),
    ("Thai red curry paste", "fridge", 60, "opened {-2}", "manual", None, (114, "g")),
    ("Onions", "pantry", 30, "bought {-3}", "manual", None, (3, "count")),
    ("Paprika", "pantry", 365, "bought {-10}", "manual", None, (50, "g")),
    ("Lemons", "fridge", 14, "bought {-3}", "manual", None, (3, "count")),
    ("Fresh parsley", "fridge", 5, "bought {-3}", "manual", None, (1, "count")),
    ("Chicken stock", "pantry", 365, "bought {-3}", "manual", None, (900, "ml")),
]

ALLERGIES = ["peanut"]
CUISINES = ["italian", "mexican", "korean"]


def reseed(session: Session, user_id: str) -> tuple[int, int]:
    """Empty one pantry and fill it with the demo items. Returns (taken out, added)."""
    removed = reset(session, user_id)
    added = seed(session, user_id)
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
        for name, storage, days, note, source, upc, amount in EXTRA_ITEMS
    )
    session.merge(
        UserPreferencesRow(
            user_id=user_id,
            allergies=ALLERGIES,
            custom_allergies=[],
            diets=[],
            cuisines=CUISINES,
        )
    )
    session.commit()
    return removed, added + len(EXTRA_ITEMS)


def main() -> None:
    emails = sys.argv[1:] or DEMO_ACCOUNTS
    missing = False
    with SessionLocal() as db:
        for email in emails:
            user_id = find_user_id(db, email)
            if user_id is None:
                print(f"{email}: no account. Sign up in the app first.")
                missing = True
                continue
            removed, added = reseed(db, user_id)
            print(f"{email}: took out {removed} items, added {added}, dated from {date.today()}.")
    if missing:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
