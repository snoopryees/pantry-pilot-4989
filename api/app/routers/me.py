"""The signed-in user's food preferences (asked for on first sign-in and editable later), the other
household members they cook for, their next shopping trip and the devices that get push
notifications."""

from datetime import UTC, date, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import UserDep
from app.config import get_settings
from app.db import (
    HouseholdMemberRow,
    MealScheduleRow,
    PantryItemRow,
    PushSubscriptionRow,
    ShoppingSettingsRow,
    UserPreferencesRow,
)
from app.models import (
    Me,
    MealSchedule,
    Member,
    MemberCreate,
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

# More people than any household cooks for. Stops one account from adding thousands of rows.
MAX_MEMBERS = 12


def load_preferences(session: Session, user_id: str) -> Preferences:
    """The user's saved preferences, or empty ones if they haven't saved any."""
    row = session.get(UserPreferencesRow, user_id)
    return Preferences.model_validate(row) if row else Preferences()


def load_members(session: Session, user_id: str) -> list[Member]:
    """The other people the user cooks for, oldest first."""
    rows = session.scalars(
        select(HouseholdMemberRow)
        .where(HouseholdMemberRow.user_id == user_id)
        .order_by(HouseholdMemberRow.created_at, HouseholdMemberRow.id)
    )
    return [Member.model_validate(row) for row in rows]


def load_household_preferences(session: Session, user_id: str) -> Preferences:
    """Everyone's preferences together, for the meal planner. Every meal has to fit everyone, so
    any member's allergy or diet is a rule for the whole plan. Cuisines are everyone's favourites.
    """
    people = [load_preferences(session, user_id), *load_members(session, user_id)]
    return Preferences(
        **{
            field: [value for person in people for value in getattr(person, field)]
            for field in ("allergies", "custom_allergies", "diets", "cuisines")
        }
    )


def _me(session: Session, user_id: str) -> Me:
    row = session.get(UserPreferencesRow, user_id)
    preferences = Preferences.model_validate(row) if row else Preferences()
    return Me(
        onboarded=row is not None,
        preferences=preferences,
        members=load_members(session, user_id),
    )


@router.get("", response_model=Me)
def get_me(session: SessionDep, user_id: UserDep) -> Me:
    return _me(session, user_id)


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
    return _me(session, user_id)


def _get_member(session: Session, member_id: str, user_id: str) -> HouseholdMemberRow:
    """The user's member. Someone else's is a 404 too, so ids don't reveal other households."""
    row = session.get(HouseholdMemberRow, member_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Household member not found")
    return row


def _fill_member(row: HouseholdMemberRow, body: MemberCreate) -> None:
    row.name = body.name
    row.allergies = list(body.allergies)
    row.custom_allergies = list(body.custom_allergies)
    row.diets = list(body.diets)
    row.cuisines = list(body.cuisines)
    row.updated_at = datetime.now(UTC)


@router.post("/members", response_model=Member, status_code=status.HTTP_201_CREATED)
def add_member(body: MemberCreate, session: SessionDep, user_id: UserDep) -> HouseholdMemberRow:
    """Add someone the user cooks for. Their allergies and diets apply to every meal plan."""
    if len(load_members(session, user_id)) >= MAX_MEMBERS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"A household can have up to {MAX_MEMBERS} other people",
        )
    row = HouseholdMemberRow(user_id=user_id)
    _fill_member(row, body)
    session.add(row)
    session.commit()
    return row


@router.put("/members/{member_id}", response_model=Member)
def update_member(
    member_id: str, body: MemberCreate, session: SessionDep, user_id: UserDep
) -> HouseholdMemberRow:
    """Replace a member's name and preferences."""
    row = _get_member(session, member_id, user_id)
    _fill_member(row, body)
    session.commit()
    return row


@router.delete("/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(member_id: str, session: SessionDep, user_id: UserDep) -> Response:
    session.delete(_get_member(session, member_id, user_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def load_meal_schedule(session: Session, user_id: str) -> MealSchedule:
    """Which meals to plan on each weekday. Dinner every day until the user changes it."""
    row = session.get(MealScheduleRow, user_id)
    return MealSchedule(days=row.days) if row else MealSchedule()


@router.get("/meal-schedule", response_model=MealSchedule)
def get_meal_schedule(session: SessionDep, user_id: UserDep) -> MealSchedule:
    return load_meal_schedule(session, user_id)


@router.put("/meal-schedule", response_model=MealSchedule)
def save_meal_schedule(body: MealSchedule, session: SessionDep, user_id: UserDep) -> MealSchedule:
    """Replace which meals to plan on each weekday (Monday first). At least one is needed."""
    row = session.get(MealScheduleRow, user_id)
    if row is None:
        row = MealScheduleRow(user_id=user_id)
        session.add(row)
    row.days = [list(day) for day in body.days]
    row.updated_at = datetime.now(UTC)
    session.commit()
    return load_meal_schedule(session, user_id)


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
        out_of_staples=list(row.out_of_staples or []) if row else [],
        next_trip=trip.next_trip,
        trip_status=trip.status,
        last_trip=trip.last_trip,
    )


def _settings_row(session: Session, user_id: str) -> ShoppingSettingsRow:
    row = session.get(ShoppingSettingsRow, user_id)
    if row is None:
        row = ShoppingSettingsRow(user_id=user_id, plan_with_groceries=True, out_of_staples=[])
        session.add(row)
    return row


@router.get("/shopping", response_model=ShoppingStatus)
def get_shopping(session: SessionDep, user_id: UserDep) -> ShoppingStatus:
    return load_shopping(session, user_id)


@router.put("/shopping", response_model=ShoppingStatus)
def save_shopping(body: ShoppingSettings, session: SessionDep, user_id: UserDep) -> ShoppingStatus:
    """Replace the usual weekday, how many weeks apart trips are, the date override (null goes
    back to the usual day) and the plan-with-groceries setting. The basics the user is out of
    are replaced too, unless they're left out (null)."""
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
    if body.out_of_staples is not None:
        row.out_of_staples = list(body.out_of_staples)
    row.updated_at = datetime.now(UTC)
    session.commit()
    return load_shopping(session, user_id)


@router.post("/shopping/done", response_model=ShoppingStatus)
def record_trip(session: SessionDep, user_id: UserDep) -> ShoppingStatus:
    """ "I went shopping": a trip today, for when there's no receipt to scan. Ends any override,
    and the basics the user was out of count as bought."""
    row = _settings_row(session, user_id)
    row.last_shopped_on = date.today()
    row.out_of_staples = []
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
