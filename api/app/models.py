"""Shared request/response shapes. Keep these in sync with web/src/data/mock.js."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

Storage = Literal["fridge", "freezer", "pantry"]
Source = Literal["upc", "plu", "detector", "manual"]
ChipVariant = Literal["urgent", "soon", "fresh", "neutral"]
Outcome = Literal["used", "tossed", "kept"]  # "kept" is the "Still have some" check-in answer
ItemName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ApiModel(BaseModel):
    """snake_case in Python, camelCase on the wire (matches the web app)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Chip(ApiModel):
    variant: ChipVariant
    label: str


class PantryItem(ApiModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    storage: Storage
    best_before: date | None = None
    note: str = ""
    source: Source
    upc: str | None = None
    purchased_on: date | None = None
    freezer_days: int | None = None


class PantryItemCreate(ApiModel):
    name: ItemName
    storage: Storage
    best_before: date | None = None
    note: str = ""
    source: Source = "manual"
    upc: str | None = None
    purchased_on: date | None = None


class PantryItemUpdate(ApiModel):
    """Partial update: only the fields sent are changed.

    The Field(default=None) fields are required columns, so an omitted field is fine but an
    explicit null is rejected. The `| None` fields can be cleared by sending null.
    """

    name: ItemName = Field(default=None)
    storage: Storage = Field(default=None)
    best_before: date | None = None
    note: str = Field(default=None)
    source: Source = Field(default=None)
    upc: str | None = None
    purchased_on: date | None = None


class ItemLogCreate(ApiModel):
    outcome: Outcome


class ReceiptLine(ApiModel):
    id: str
    name: str
    note: str = ""
    chip: Chip | None = None


class ReceiptResult(ApiModel):
    store: str
    date: str
    items_read: int
    needs_review: list[ReceiptLine]
    matched: list[ReceiptLine]
    more_matched: int = 0


class MealUse(ApiModel):
    label: str
    variant: ChipVariant


class Meal(ApiModel):
    id: str
    when: str
    title: str
    uses: list[MealUse]
    ingredients: list[str] = []


class MealPlan(ApiModel):
    summary: str
    meals: list[Meal]
    more_days: int = 0
    extras: list[str] = []
    critic: str = ""
