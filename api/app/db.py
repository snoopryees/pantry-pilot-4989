"""Pantry database (long-term memory): SQLAlchemy engine, session dependency and tables."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, LargeBinary, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import get_settings
from app.services.foodkeeper import freezer_days

database_url = get_settings().database_url

# FastAPI runs sync routes in a threadpool, so a SQLite connection can cross threads.
engine = create_engine(
    database_url,
    connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
    """SQLite ignores foreign keys unless this is switched on for each connection."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with SessionLocal() as session:
        yield session


def get_session_factory() -> sessionmaker[Session]:
    """FastAPI dependency for work that outlives the request (a receipt read in the background):
    the request's own session is closed by then. Tests swap in their own database's factory."""
    return SessionLocal


def _new_id() -> str:
    return uuid4().hex


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class PantryItemRow(Base):
    """One item in the pantry. Used and tossed items keep their row, with removed_at set."""

    __tablename__ = "pantry_items"

    id: Mapped[str] = mapped_column(primary_key=True, default=_new_id)
    # Supabase auth user id (the token's `sub`). Every pantry query filters on it.
    user_id: Mapped[str] = mapped_column(index=True)
    name: Mapped[str]
    storage: Mapped[str]
    best_before: Mapped[date | None]
    note: Mapped[str] = mapped_column(default="")
    source: Mapped[str]
    upc: Mapped[str | None]
    purchased_on: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    thawed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the item first went into the freezer. Refreezing doesn't restart its freezer time.
    frozen_on: Mapped[date | None]
    # Fridge days a thawed item had left when it was refrozen. The next thaw gives back only
    # these, so a freeze/thaw cycle pauses the after-thawing clock instead of restarting it.
    thawed_days_left: Mapped[int | None]
    # How much is left, in `unit` ("g", "ml" or "count"). Both are null when it isn't tracked.
    quantity: Mapped[float | None]
    unit: Mapped[str | None]

    @property
    def thawed(self) -> bool:
        return self.thawed_at is not None

    @property
    def frozen_since(self) -> date:
        """When the freezer time started. Items added straight to the freezer count from then."""
        if self.frozen_on is not None:
            return self.frozen_on
        if self.purchased_on is not None:
            return self.purchased_on
        return (self.created_at or _now()).date()

    @property
    def freezer_days(self) -> int | None:
        """How long freezing this item would keep it, if that's worth suggesting.

        A thawed item (thawed in the fridge, the only way the app thaws) can be refrozen while
        it's still within its after-thawing date. Its freezer time counts from when it was
        first frozen, so freeze/thaw cycles never stretch it.
        """
        if self.storage == "freezer":
            return None
        days = freezer_days(self.name, self.storage)
        if days is None or not self.thawed:
            return days
        today = date.today()
        if self.best_before is None or self.best_before < today:
            return None
        left = (self.frozen_since + timedelta(days=days) - today).days
        return left if left > 0 else None


class ItemLogRow(Base):
    """One check-in answer. Feeds replanning, expiry learning and the waste evaluation."""

    __tablename__ = "item_logs"

    id: Mapped[str] = mapped_column(primary_key=True, default=_new_id)
    item_id: Mapped[str] = mapped_column(ForeignKey("pantry_items.id"), index=True)
    outcome: Mapped[str]
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserPreferencesRow(Base):
    """A user's allergies, diets and favourite cuisines. No row yet means first sign-in."""

    __tablename__ = "user_preferences"

    # Supabase auth user id, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(primary_key=True)
    allergies: Mapped[list[str]] = mapped_column(JSON, default=list)
    custom_allergies: Mapped[list[str]] = mapped_column(JSON, default=list)
    diets: Mapped[list[str]] = mapped_column(JSON, default=list)
    cuisines: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HouseholdMemberRow(Base):
    """Someone else the account cooks for, with their own allergies, diets and cuisines. The
    account holder's own answers stay in user_preferences. Meal plans keep to everyone's rules."""

    __tablename__ = "household_members"

    id: Mapped[str] = mapped_column(primary_key=True, default=_new_id)
    # Supabase auth user id of the account they belong to, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(index=True)
    name: Mapped[str]
    allergies: Mapped[list[str]] = mapped_column(JSON, default=list)
    custom_allergies: Mapped[list[str]] = mapped_column(JSON, default=list)
    diets: Mapped[list[str]] = mapped_column(JSON, default=list)
    cuisines: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ShoppingSettingsRow(Base):
    """How the user shops: their usual weekday, a date that overrides it, and whether meals may
    count on what they'll buy. See app/services/shopping.py for how the next trip is worked out.

    Kept apart from user_preferences: saving preferences replaces them all, and a row there means
    onboarding is done.
    """

    __tablename__ = "shopping_settings"

    # Supabase auth user id, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(primary_key=True)
    shopping_weekday: Mapped[int | None]  # 0 is Monday, like date.weekday()
    shopping_every_weeks: Mapped[int] = mapped_column(default=1)  # 1 to 4
    shopping_on: Mapped[date | None]  # a date the user picked for the next trip
    shopping_on_saved: Mapped[date | None]  # when they picked it
    last_shopped_on: Mapped[date | None]  # the last "I went shopping" (receipts count too)
    plan_with_groceries: Mapped[bool] = mapped_column(default=True)
    # Basics (salt, pepper, sugar, water) the user has run out of. "I went shopping" clears it.
    out_of_staples: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MealScheduleRow(Base):
    """Which meals the user wants planned on each weekday (see MealSchedule). No row means the
    default: dinner every day."""

    __tablename__ = "meal_schedules"

    # Supabase auth user id, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(primary_key=True)
    days: Mapped[list[list[str]]] = mapped_column(JSON)  # 7 lists, Monday first
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PushSubscriptionRow(Base):
    """One browser or installed app that asked for push notifications ("Notify me").

    The endpoint is the push service URL the browser handed out. It's unique: a device that signs
    in as someone else moves to that user. p256dh and auth encrypt what's sent to it.
    """

    __tablename__ = "push_subscriptions"

    id: Mapped[str] = mapped_column(primary_key=True, default=_new_id)
    # Supabase auth user id, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(index=True)
    endpoint: Mapped[str] = mapped_column(unique=True)
    p256dh: Mapped[str]
    auth: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # The day the daily job last sent here, so running it twice in a day doesn't send twice.
    last_notified_on: Mapped[date | None]


class ReceiptScanRow(Base):
    """One receipt photo being read in the background, then waiting for Review receipt.

    The photo itself is never stored: it's only held in memory while it's read. `result` is the
    ReceiptResult (snake_case JSON). `last_polled_at` is when the app last asked about it, so a
    "receipt ready" push only goes out when the app isn't open to show its own banner.
    """

    __tablename__ = "receipt_scans"

    id: Mapped[str] = mapped_column(primary_key=True, default=_new_id)
    # Supabase auth user id, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(index=True)
    status: Mapped[str] = mapped_column(default="reading")  # reading | ready | failed
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_polled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # Saved to the pantry or dismissed: the app stops showing it.
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductLookupRow(Base):
    """Open Food Facts' answer for one barcode, shared by everyone (no user in it), so the same
    product is looked up once rather than on every receipt: Open Food Facts rate-limits bursts,
    and a 34-item receipt is a burst. `product` is None when it doesn't have the barcode."""

    __tablename__ = "product_lookups"

    barcode: Mapped[str] = mapped_column(primary_key=True)
    product: Mapped[dict | None] = mapped_column(JSON)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TrainingPhotoRow(Base):
    """A haul photo the user checked on Add loose items, kept for training the grocery detector.

    `image` is a JPEG re-encoded by the API (at most 1280 px on its long side, with no EXIF, so no
    location). Once the photo is in the team's Roboflow project it's set to None and `sent_at` is
    set: the photos are what fill the database, and the boxes are kept for measuring the detector.

    `labels` are the boxes after the user's fixes and `detected` what the detector found before
    them, both as [{label, x, y, w, h}]: the top-left corner and size, 0-1 of the photo. A photo
    with no labels still helps: it teaches the model what isn't food.
    `python -m app.export_training` writes them out in YOLO format for ml/grocery_detector.
    """

    __tablename__ = "training_photos"

    id: Mapped[str] = mapped_column(primary_key=True, default=_new_id)
    # Supabase auth user id, like PantryItemRow.user_id.
    user_id: Mapped[str] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    image: Mapped[bytes | None] = mapped_column(LargeBinary)
    width: Mapped[int]
    height: Mapped[int]
    labels: Mapped[list] = mapped_column(JSON)
    detected: Mapped[list] = mapped_column(JSON)
    # Roboflow's image id once the API sent it there (only with ROBOFLOW_API_KEY set).
    roboflow_id: Mapped[str | None]
    # When the photo reached Roboflow (the API's upload, or export_training --forget-sent).
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrainingOptOutRow(Base):
    """A user who turned off sharing haul photos for training. Sharing is on until they do, so
    the table only holds the people who said no."""

    __tablename__ = "training_opt_outs"

    user_id: Mapped[str] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
