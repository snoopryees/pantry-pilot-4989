"""Shared request/response shapes. Keep these in sync with web/src/data/mock.js."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

Storage = Literal["fridge", "freezer", "pantry"]
Source = Literal["upc", "plu", "detector", "manual"]
ChipVariant = Literal["urgent", "soon", "fresh", "neutral"]


class ApiModel(BaseModel):
    """snake_case in Python, camelCase on the wire (matches the web app)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Chip(ApiModel):
    variant: ChipVariant
    label: str


class PantryItem(ApiModel):
    id: str
    name: str
    storage: Storage
    best_before: date | None = None
    note: str = ""
    source: Source
    upc: str | None = None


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


class MealPlan(ApiModel):
    summary: str
    meals: list[Meal]
    more_days: int = 0
    extras: list[str] = []
    critic: str = ""
