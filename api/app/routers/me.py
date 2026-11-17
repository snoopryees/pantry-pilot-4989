"""The signed-in user's food preferences (asked for on first sign-in and editable later), their
next shopping trip and the devices that get push notifications."""

from datetime import UTC, date, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import UserDep
from app.config import get_settings
from app.db import PantryItemRow, PushSubscriptionRow, ShoppingSettingsRow, UserPreferencesRow
from app.models import (
    Me,
    Preferences,
    PushKey,
    PushSubscription,
    PushUnsubscribe,
    ShoppingSettings,
    ShoppingStatus,
)
from app.routers.pantry import SessionDep
from app.services.shopping import next_trip

router = APIRouter(prefix="/me", tags=["me"])


def load_preferences(session: Session, user_id: str) -> Preferences:
    """The user's saved preferences, or empty ones if they haven't saved any."""
    row = session.get(UserPreferencesRow, user_id)
    return Preferences.model_validate(row) if row else Preferences()


@router.get("", response_model=Me)
def get_me(session: SessionDep, user_id: UserDep) -> Me:
    row = session.get(UserPreferencesRow, user_id)
    preferences = Preferences.model_validate(row) if row else Preferences()
    return Me(onboarded=row is not None, preferences=preferences)


@router.put("/preferences", response_model=Me)
def save_preferences(body: Preferences, session: SessionDep, user_id: UserDep) -> Me:
    """Replace the user's preferences. Skipping the first-sign-in prompt saves empty lists."""
    row = session.get(UserPreferencesRow, user_id)
    if row is None:
        row = UserPreferencesRow(user_id=user_id)
        session.add(row)
    row.allergies = list(body.allergies)
    row.custom_allergies = list(body.custom_allergies)
    row.diets = list(body.diets)
    row.cuisines = list(body.cuisines)
    row.updated_at = datetime.now(UTC)
    session.commit()
    return Me(onboarded=True, preferences=Preferences.model_validate(row))


# Pantry items with these sources came from a receipt or a haul photo, so each one is a trip.
RECEIPT_SOURCES = ("upc", "plu", "detector")


def receipt_days(session: Session, user_id: str) -> set[date]:
    """Every purchase date of food added from a receipt, used or tossed food included."""
    rows = session.execute(
        select(PantryItemRow.purchased_on, PantryItemRow.created_at).where(
            PantryItemRow.user_id == user_id, PantryItemRow.source.in_(RECEIPT_SOURCES)
        )
    )
    return {purchased or created.date() for purchased, created in rows}


def load_shopping(session: Session, user_id: str) -> ShoppingStatus:
    """The user's shopping settings and their next trip (see app/services/shopping.py)."""
    today = date.today()
    row = session.get(ShoppingSettingsRow, user_id)
    weekday = row.shopping_weekday if row else None
    every_weeks = row.shopping_every_weeks if row else 1
    trip = next_trip(
        today,
        weekday,
        receipt_days(session, user_id),
        every_weeks=every_weeks,
        manual_trip=row.last_shopped_on if row else None,
        override=row.shopping_on if row else None,
        override_saved_on=row.shopping_on_saved if row else None,
    )
    return ShoppingStatus(
        shopping_weekday=weekday,
        shopping_every_weeks=every_weeks,
        # Only while the picked date is still in charge, so the app shows what's being used.
        shopping_on=trip.next_trip if trip.status == "override" else None,
        plan_with_groceries=row.plan_with_groceries if row else True,
        next_trip=trip.next_trip,
        trip_status=trip.status,
        last_trip=trip.last_trip,
    )


def _settings_row(session: Session, user_id: str) -> ShoppingSettingsRow:
    row = session.get(ShoppingSettingsRow, user_id)
    if row is None:
        row = ShoppingSettingsRow(user_id=user_id, plan_with_groceries=True)
        session.add(row)
    return row


@router.get("/shopping", response_model=ShoppingStatus)
def get_shopping(session: SessionDep, user_id: UserDep) -> ShoppingStatus:
    return load_shopping(session, user_id)


@router.put("/shopping", response_model=ShoppingStatus)
def save_shopping(body: ShoppingSettings, session: SessionDep, user_id: UserDep) -> ShoppingStatus:
    """Replace the usual weekday, how many weeks apart trips are, the date override (null goes
    back to the usual day) and the plan-with-groceries setting."""
    today = date.today()
    if body.shopping_on is not None and body.shopping_on < today:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The shopping date can't be in the past"
        )
    row = _settings_row(session, user_id)
    if body.shopping_on != row.shopping_on:
        row.shopping_on_saved = today if body.shopping_on is not None else None
    row.shopping_weekday = body.shopping_weekday
    row.shopping_every_weeks = body.shopping_every_weeks
    row.shopping_on = body.shopping_on
    row.plan_with_groceries = body.plan_with_groceries
    row.updated_at = datetime.now(UTC)
    session.commit()
    return load_shopping(session, user_id)


@router.post("/shopping/done", response_model=ShoppingStatus)
def record_trip(session: SessionDep, user_id: UserDep) -> ShoppingStatus:
    """ "I went shopping": a trip today, for when there's no receipt to scan. Ends any override."""
    row = _settings_row(session, user_id)
    row.last_shopped_on = date.today()
    row.shopping_on = None
    row.shopping_on_saved = None
    row.updated_at = datetime.now(UTC)
    session.commit()
    return load_shopping(session, user_id)


@router.get("/push/key", response_model=PushKey)
def push_key(user_id: UserDep) -> PushKey:
    """The key the browser subscribes with. 503 while push isn't set up (no VAPID keys)."""
    settings = get_settings()
    if not settings.push_enabled:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="Notifications aren't set up on the server"
        )
    return PushKey(public_key=settings.vapid_public_key)


@router.post("/push", status_code=status.HTTP_204_NO_CONTENT)
def subscribe_push(body: PushSubscription, session: SessionDep, user_id: UserDep) -> Response:
    """Save this device for the daily best-before notification. Saving it again is fine, and a
    device that was someone else's (a shared phone, signed in as a new user) moves to this user."""
    row = session.scalar(
        select(PushSubscriptionRow).where(PushSubscriptionRow.endpoint == body.endpoint)
    )
    if row is None:
        row = PushSubscriptionRow(endpoint=body.endpoint)
        session.add(row)
    if row.user_id != user_id:
        row.last_notified_on = None
    row.user_id = user_id
    row.p256dh = body.keys.p256dh
    row.auth = body.keys.auth
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/push", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe_push(body: PushUnsubscribe, session: SessionDep, user_id: UserDep) -> Response:
    """Stop notifying this device. Only the caller's own devices can be removed."""
    session.execute(
        delete(PushSubscriptionRow).where(
            PushSubscriptionRow.endpoint == body.endpoint, PushSubscriptionRow.user_id == user_id
        )
    )
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
