"""Shared request/response shapes. Keep these in sync with web/src/data/mock.js."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic.alias_generators import to_camel

Storage = Literal["fridge", "freezer", "pantry"]
Source = Literal["upc", "plu", "detector", "manual"]
ChipVariant = Literal["urgent", "soon", "fresh", "neutral"]
Outcome = Literal["used", "tossed", "kept"]  # "kept" is the "Still have some" check-in answer
ItemName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# Preference options. Keep in sync with web/src/data/preferences.js. Every Allergy and Diet must be
# a key of ALLERGENS / DIETS in app/agents/critic_rules.py (a test checks this).
Allergy = Literal[
    "peanut", "tree nut", "dairy", "egg", "gluten", "soy", "fish", "shellfish", "sesame", "mustard"
]
Diet = Literal["vegetarian", "vegan", "pescatarian", "halal", "no pork", "no beef"]
Cuisine = Literal[
    "italian",
    "mexican",
    "chinese",
    "japanese",
    "korean",
    "indian",
    "thai",
    "vietnamese",
    "filipino",
    "mediterranean",
    "middle eastern",
    "north american",
]
CustomAllergy = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=40)
]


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
    recipe_id: str | None = None  # the TheMealDB recipe it was built from, if any
    image: str | None = None  # that recipe's photo, for the swipe cards
    recipe_url: str | None = None  # that recipe's page, with the full method and measures
    have: list[str] = []  # ingredients already in the pantry
    need: list[str] = []  # ingredients to buy
    steps: list[str] = []  # how to make it


class Preferences(ApiModel):
    """What the meal planner must avoid (allergies, diets) and should lean toward (cuisines).

    Allergies, custom allergies and diets are hard rules the critic enforces. Cuisines are a hint.
    """

    model_config = ConfigDict(from_attributes=True)

    allergies: list[Allergy] = Field(default=[], max_length=20)
    custom_allergies: list[CustomAllergy] = Field(default=[], max_length=10)
    diets: list[Diet] = Field(default=[], max_length=20)
    cuisines: list[Cuisine] = Field(default=[], max_length=20)

    @field_validator("allergies", "custom_allergies", "diets", "cuisines")
    @classmethod
    def _drop_repeats(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))


class Me(ApiModel):
    """The signed-in user. `onboarded` is False until they save or skip the first-sign-in prompt."""

    onboarded: bool
    preferences: Preferences


class MealPlan(ApiModel):
    summary: str
    meals: list[Meal]
    more_days: int = 0
    extras: list[str] = []
    critic: str = ""
