from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import ItemLogRow, PantryItemRow, get_session
from app.models import ItemLogCreate, PantryItem, PantryItemCreate, PantryItemUpdate
from app.services.foodkeeper import estimate_best_before

router = APIRouter(prefix="/pantry", tags=["pantry"])

SessionDep = Annotated[Session, Depends(get_session)]


def _get_item(session: Session, item_id: str) -> PantryItemRow:
    item = session.get(PantryItemRow, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Pantry item not found")
    return item


@router.get("", response_model=list[PantryItem])
def list_pantry(session: SessionDep) -> list[PantryItemRow]:
    """Items still in the pantry, soonest best-before first and unknown dates last."""
    query = (
        select(PantryItemRow)
        .where(PantryItemRow.removed_at.is_(None))
        .order_by(PantryItemRow.best_before.asc().nulls_last(), PantryItemRow.name)
    )
    return list(session.scalars(query))


@router.post("", response_model=PantryItem, status_code=status.HTTP_201_CREATED)
def add_item(body: PantryItemCreate, session: SessionDep) -> PantryItemRow:
    """Add an item. With a purchase date but no best-before, the date is estimated."""
    values = body.model_dump()
    if values["best_before"] is None and values["purchased_on"] is not None:
        values["best_before"] = estimate_best_before(
            values["purchased_on"], values["storage"], name=values["name"]
        )
    item = PantryItemRow(**values)
    session.add(item)
    session.commit()
    return item


@router.patch("/{item_id}", response_model=PantryItem)
def update_item(item_id: str, body: PantryItemUpdate, session: SessionDep) -> PantryItemRow:
    item = _get_item(session, item_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    session.commit()
    return item


@router.post("/{item_id}/log", response_model=PantryItem)
def log_item(item_id: str, body: ItemLogCreate, session: SessionDep) -> PantryItemRow:
    """Record a check-in answer. "used" and "tossed" take the item out of the pantry."""
    item = _get_item(session, item_id)
    if item.removed_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Item was already used or tossed")

    now = datetime.now(UTC)
    session.add(ItemLogRow(item_id=item.id, outcome=body.outcome, logged_at=now))
    if body.outcome != "kept":
        item.removed_at = now
    session.commit()
    return item
