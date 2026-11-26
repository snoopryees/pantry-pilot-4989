from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.critic_rules import in_pantry, staples_in
from app.auth import UserDep
from app.db import ItemLogRow, PantryItemRow, get_session
from app.models import (
    CookApplyIn,
    CookChange,
    CookPreviewIn,
    ItemLogCreate,
    PantryItem,
    PantryItemCreate,
    PantryItemUpdate,
)
from app.services.amounts import amount_from_name
from app.services.foodkeeper import estimate_best_before, thawed_days

router = APIRouter(prefix="/pantry", tags=["pantry"])

SessionDep = Annotated[Session, Depends(get_session)]

# More lines than any grocery receipt has. Stops one request from adding thousands of rows.
MAX_BULK_ITEMS = 200


def _get_item(session: Session, item_id: str, user_id: str) -> PantryItemRow:
    """The user's item. Someone else's item is a 404 too, so ids don't reveal other pantries."""
    item = session.get(PantryItemRow, item_id)
    if item is None or item.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Pantry item not found")
    return item


def _get_active_item(session: Session, item_id: str, user_id: str) -> PantryItemRow:
    item = _get_item(session, item_id, user_id)
    if item.removed_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Item was already used or tossed")
    return item


@router.get("", response_model=list[PantryItem])
def list_pantry(session: SessionDep, user_id: UserDep) -> list[PantryItemRow]:
    """Items still in the user's pantry, soonest best-before first and unknown dates last."""
    query = (
        select(PantryItemRow)
        .where(PantryItemRow.user_id == user_id, PantryItemRow.removed_at.is_(None))
        .order_by(PantryItemRow.best_before.asc().nulls_last(), PantryItemRow.name)
    )
    return list(session.scalars(query))


def _new_item(body: PantryItemCreate, user_id: str) -> PantryItemRow:
    """A row for a new item. With a purchase date but no best-before, the date is estimated.
    With no amount, one written in the name is used ("Large eggs, 12" starts with 12)."""
    values = body.model_dump()
    if values["best_before"] is None and values["purchased_on"] is not None:
        values["best_before"] = estimate_best_before(
            values["purchased_on"], values["storage"], name=values["name"]
        )
    if values["quantity"] is None and (amount := amount_from_name(values["name"])):
        values["quantity"], values["unit"] = amount
    return PantryItemRow(**values, user_id=user_id)


@router.post("", response_model=PantryItem, status_code=status.HTTP_201_CREATED)
def add_item(body: PantryItemCreate, session: SessionDep, user_id: UserDep) -> PantryItemRow:
    """Add an item. With a purchase date but no best-before, the date is estimated."""
    item = _new_item(body, user_id)
    session.add(item)
    session.commit()
    return item


@router.post("/bulk", response_model=list[PantryItem], status_code=status.HTTP_201_CREATED)
def add_items(
    body: Annotated[list[PantryItemCreate], Field(min_length=1, max_length=MAX_BULK_ITEMS)],
    session: SessionDep,
    user_id: UserDep,
) -> list[PantryItemRow]:
    """Add several items at once, such as a whole receipt. All are saved, or none are."""
    items = [_new_item(item, user_id) for item in body]
    session.add_all(items)
    session.commit()
    return items


@router.patch("/{item_id}", response_model=PantryItem)
def update_item(
    item_id: str, body: PantryItemUpdate, session: SessionDep, user_id: UserDep
) -> PantryItemRow:
    item = _get_item(session, item_id, user_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    session.commit()
    return item


@router.post("/{item_id}/freeze", response_model=PantryItem)
def freeze_item(item_id: str, session: SessionDep, user_id: UserDep) -> PantryItemRow:
    """Move an item to the freezer.

    A first freeze gets the full freezer time from today. A refrozen (thawed) item keeps the
    freezer time it had left and remembers how many fridge days it had, for the next thaw.
    """
    item = _get_active_item(session, item_id, user_id)
    days = item.freezer_days
    if days is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This item can't be frozen")
    today = date.today()
    if item.thawed:
        item.thawed_days_left = (item.best_before - today).days
        item.frozen_on = item.frozen_since
    else:
        item.frozen_on = today
    item.storage = "freezer"
    item.best_before = today + timedelta(days=days)
    session.commit()
    return item


@router.post("/{item_id}/thaw", response_model=PantryItem)
def thaw_item(item_id: str, session: SessionDep, user_id: UserDep) -> PantryItemRow:
    """Move a frozen item to the fridge.

    The first thaw starts FoodKeeper's after-thawing time from today. Later thaws pick up the
    fridge days the item had left when it was refrozen.
    """
    item = _get_active_item(session, item_id, user_id)
    if item.storage != "freezer":
        raise HTTPException(status.HTTP_409_CONFLICT, detail="This item isn't in the freezer")
    if item.thawed_days_left is not None:
        days = item.thawed_days_left
    else:
        days = thawed_days(item.name)
    item.frozen_on = item.frozen_since
    item.thawed_days_left = None
    item.storage = "fridge"
    item.thawed_at = datetime.now(UTC)
    item.best_before = date.today() + timedelta(days=days)
    session.commit()
    return item


def _soonest_first(item: PantryItemRow) -> tuple[bool, date]:
    return (item.best_before is None, item.best_before or date.max)


@router.post("/cook/preview", response_model=list[CookChange])
def cook_preview(body: CookPreviewIn, session: SessionDep, user_id: UserDep) -> list[CookChange]:
    """What cooking a meal would take out of the pantry, for the user to check before anything
    changes. Each ingredient is matched to the pantry item it names (the critic's strict match),
    the soonest-expiring first when there are several; staples and ingredients the pantry doesn't
    have are left out. Nothing is saved."""
    items = sorted(list_pantry(session, user_id), key=_soonest_first)
    changes: list[CookChange] = []
    taken: set[str] = set()
    for ingredient in body.ingredients:
        if staples_in(ingredient.name) is not None:
            continue
        item = next(
            (i for i in items if i.id not in taken and in_pantry(ingredient.name, [i.name])),
            None,
        )
        if item is None:
            continue
        taken.add(item.id)
        change = CookChange(
            ingredient=ingredient.name,
            item_id=item.id,
            item_name=item.name,
            action="ask",
            item_quantity=item.quantity,
            item_unit=item.unit,
        )
        tracked = item.quantity is not None and item.unit is not None
        if tracked and ingredient.quantity is not None and ingredient.unit == item.unit:
            used = min(ingredient.quantity, item.quantity)
            left = round(item.quantity - used, 2)
            change.action = "use_up" if left <= 0 else "subtract"
            change.quantity, change.unit, change.left = round(used, 2), item.unit, max(left, 0)
        changes.append(change)
    return changes


@router.post("/cook", response_model=list[PantryItem])
def cook(body: CookApplyIn, session: SessionDep, user_id: UserDep) -> list[PantryItemRow]:
    """Take what a cooked meal used out of the pantry, as the user confirmed it. An amount comes
    off the item; an item used up (or brought down to nothing) leaves the pantry with a "used"
    check-in. Items already used or tossed are skipped. Returns the items that changed."""
    now = datetime.now(UTC)
    changed: list[PantryItemRow] = []
    for change in body.changes:
        item = _get_item(session, change.item_id, user_id)
        if item.removed_at is not None:
            continue
        used_up = change.used_up
        if not used_up and change.quantity is not None and item.quantity is not None:
            item.quantity = round(max(item.quantity - change.quantity, 0), 2)
            used_up = item.quantity <= 0
        if used_up:
            item.removed_at = now
            session.add(ItemLogRow(item_id=item.id, outcome="used", logged_at=now))
        changed.append(item)
    session.commit()
    return changed


@router.post("/{item_id}/log", response_model=PantryItem)
def log_item(
    item_id: str, body: ItemLogCreate, session: SessionDep, user_id: UserDep
) -> PantryItemRow:
    """Record a check-in answer. "used" and "tossed" take the item out of the pantry, and
    "still_good" moves its best-before to tomorrow so it is checked again then."""
    item = _get_active_item(session, item_id, user_id)

    now = datetime.now(UTC)
    session.add(ItemLogRow(item_id=item.id, outcome=body.outcome, logged_at=now))
    if body.outcome == "still_good":
        item.best_before = date.today() + timedelta(days=1)
    elif body.outcome != "kept":
        item.removed_at = now
    session.commit()
    return item
