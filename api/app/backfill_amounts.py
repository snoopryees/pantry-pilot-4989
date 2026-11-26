"""Fill in "how much is left" on pantry items added before amounts were filled in automatically.

    python -m app.backfill_amounts --user you@example.com            # show what would change
    python -m app.backfill_amounts --user you@example.com --apply    # change it
    python -m app.backfill_amounts --all --apply                      # every pantry

Only items still in the pantry with no amount are touched; an amount anyone set is never changed.
Each gets the first of: the amount in its name ("Large eggs, 12"), its barcode's package size
from the Open Food Facts answers already saved (no new lookups), a loose item's count from its
note ("3 from haul photo"), and the usual amount for its name from the LLM (one call for all of
them, the same one receipts use). Items none of these give an amount stay untracked.
"""

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import PantryItemRow, ProductLookupRow, SessionLocal
from app.models import Unit
from app.services.amounts import amount_from_haul_note, amount_from_name
from app.services.name_decode import DecodedName, decode_names
from app.services.receipt_pipeline import package_amount

Decoder = Callable[[list[str]], Awaitable[list[DecodedName | None]]]


@dataclass
class Fill:
    item: PantryItemRow
    amount: tuple[float, Unit]
    source: str  # where the amount came from, for the printout


def _known_amount(session: Session, item: PantryItemRow) -> Fill | None:
    if amount := amount_from_name(item.name):
        return Fill(item, amount, "name")
    if item.upc:
        cached = session.get(ProductLookupRow, item.upc)
        if cached and cached.product and (amount := package_amount(cached.product.get("quantity"))):
            return Fill(item, amount, "Open Food Facts")
    if item.source == "detector" and (amount := amount_from_haul_note(item.note)):
        return Fill(item, amount, "haul photo")
    return None


def plan(session: Session, user_id: str | None, decode: Decoder = decode_names) -> list[Fill]:
    """The amounts to fill in: for one user's pantry, or every pantry when user_id is None."""
    query = select(PantryItemRow).where(
        PantryItemRow.removed_at.is_(None), PantryItemRow.quantity.is_(None)
    )
    if user_id:
        query = query.where(PantryItemRow.user_id == user_id)
    items = list(session.scalars(query.order_by(PantryItemRow.created_at)))

    fills, unknown = [], []
    for item in items:
        if fill := _known_amount(session, item):
            fills.append(fill)
        else:
            unknown.append(item)
    if unknown:
        guesses = asyncio.run(decode([item.name for item in unknown]))
        for item, guess in zip(unknown, guesses, strict=True):
            if guess and guess.amount:
                fills.append(Fill(item, guess.amount, "usual amount"))
    return fills


def apply(session: Session, fills: list[Fill]) -> None:
    for fill in fills:
        if fill.item.quantity is None:  # set meanwhile: leave it
            fill.item.quantity, fill.item.unit = fill.amount
    session.commit()


def _user_id(session: Session, email: str) -> str:
    found = session.execute(
        text("select id from auth.users where lower(email) = lower(:email)"), {"email": email}
    ).scalar()
    if found is None:
        raise SystemExit(f"No user with the email {email}")
    return str(found)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--user", help="the email of the pantry to fill in")
    who.add_argument("--all", action="store_true", help="every pantry")
    parser.add_argument("--apply", action="store_true", help="save the changes (else just show)")
    args = parser.parse_args()

    with SessionLocal() as session:
        user_id = None if args.all else _user_id(session, args.user)
        fills = plan(session, user_id)
        for fill in fills:
            quantity, unit = fill.amount
            print(f"{fill.item.name}: {quantity:g} {unit} (from {fill.source})")
        if not fills:
            print("Nothing to fill in.")
        elif args.apply:
            apply(session, fills)
            print(f"Filled in {len(fills)} amounts.")
        else:
            print(f"{len(fills)} amounts to fill in. Run again with --apply to save them.")


if __name__ == "__main__":
    main()
