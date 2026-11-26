"""Shared request/response shapes. Keep these in sync with web/src/data/mock.js."""

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.services.shopping import MAX_EVERY_WEEKS, TripStatus

Storage = Literal["fridge", "freezer", "pantry"]
Source = Literal["upc", "plu", "detector", "manual"]
# What an amount is measured in: grams (rice), millilitres (milk) or a count (apples).
Unit = Literal["g", "ml", "count"]
Quantity = Annotated[float, Field(ge=0, le=1_000_000)]
ChipVariant = Literal["urgent", "soon", "fresh", "neutral"]
# "kept" is the "Still have some" check-in answer. "still_good" is the answer to a past-date
# prompt: the item looks fine, so its best-before moves to tomorrow and it is asked about again.
Outcome = Literal["used", "tossed", "kept", "still_good"]
# Which meal of the day. MEAL_SLOTS is the order they come in.
MealSlot = Literal["breakfast", "lunch", "dinner"]
MEAL_SLOTS: tuple[MealSlot, ...] = ("breakfast", "lunch", "dinner")
ReviewReason = Literal["name", "date"]  # what a receipt line needs from the user
# Basics every kitchen is assumed to have, so meals may use them without them being in the
# pantry. One the user says they've run out of goes on the shopping list instead. Keep in sync with
# STAPLES in web/src/components/ShoppingTrip.jsx and STAPLE_NAMES in app/agents/critic_rules.py.
Staple = Literal["salt", "pepper", "sugar", "water"]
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
    # Thawed at least once. Refreezing it is allowed but can cost some texture.
    thawed: bool = False
    # How much is left, e.g. 500 and "g". Both null when the amount isn't tracked.
    quantity: float | None = None
    unit: Unit | None = None


class PantryItemCreate(ApiModel):
    name: ItemName
    storage: Storage
    best_before: date | None = None
    note: str = ""
    source: Source = "manual"
    upc: str | None = None
    purchased_on: date | None = None
    quantity: Quantity | None = None
    unit: Unit | None = None

    @model_validator(mode="after")
    def _amount_has_a_unit(self) -> "PantryItemCreate":
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("quantity and unit go together: send both or neither")
        return self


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
    # Send both to set the amount, or both as null to stop tracking it.
    quantity: Quantity | None = None
    unit: Unit | None = None

    @model_validator(mode="after")
    def _amount_has_a_unit(self) -> "PantryItemUpdate":
        sent = self.model_fields_set
        if ("quantity" in sent) != ("unit" in sent):
            raise ValueError("quantity and unit go together: send both or neither")
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("quantity and unit go together: both set or both null")
        return self


class ItemLogCreate(ApiModel):
    outcome: Outcome


class ReceiptLine(ApiModel):
    """One item read from a receipt, with everything needed to add it to the pantry.

    `review` says what the user should check: "name" when the code couldn't be looked up, "date"
    when the item spoils fast and the package date beats an estimate. `note` says why.
    """

    id: str
    name: str
    storage: Storage
    best_before: date | None = None
    source: Source = "upc"
    upc: str | None = None
    note: str = ""
    review: ReviewReason | None = None
    # How much was bought, when the receipt says (a weighed line: 896 and "g"). Both or neither.
    quantity: float | None = None
    unit: Unit | None = None


class ReceiptResult(ApiModel):
    store: str
    purchased_on: date | None = None
    # Whether purchased_on was read off the receipt. False: the reader didn't find the date, so
    # it's the scan day, and Review receipt asks the user to check it.
    date_read: bool = False
    items_read: int  # item lines read, fees and deposits left out (as the printed count does)
    # The item count printed on the receipt (Walmart's "# ITEMS SOLD"), when it was read.
    items_printed: int | None = None
    needs_review: list[ReceiptLine]
    matched: list[ReceiptLine]
    # The sample receipt (no reader installed): shown, but Review receipt won't save it.
    sample: bool = False


ScanStatus = Literal["reading", "ready", "failed"]


class ReceiptScan(ApiModel):
    """A receipt being read in the background. `receipt` is set once it's ready."""

    id: str
    status: ScanStatus
    receipt: ReceiptResult | None = None
    error: str = ""


class StorageEstimates(ApiModel):
    """The estimated best-before date in each place it could be kept, so the form can switch."""

    fridge: date
    freezer: date
    pantry: date


class ProductLookup(ApiModel):
    """A scanned barcode's product, for the add-one-item form. `found` is False when Open Food
    Facts doesn't know the code, or didn't answer (`unavailable`): the user types the name."""

    code: str  # the barcode as looked up (UPC-A padded to 13 digits)
    found: bool
    unavailable: bool = False  # Open Food Facts didn't answer: worth trying again
    name: str = ""
    brand: str = ""
    quantity: float | None = None  # the package size, in g or ml
    unit: Unit | None = None
    storage: Storage = "pantry"
    best_before: date
    estimates: StorageEstimates


class HaulDetection(ApiModel):
    """One thing the in-browser grocery detector found in a haul photo. Its box stays in the
    browser; only the label is needed here."""

    id: Annotated[str, StringConstraints(min_length=1, max_length=20)]
    label: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    confidence: Annotated[float, Field(ge=0, le=1)]


class HaulRequest(ApiModel):
    detections: list[HaulDetection] = Field(max_length=300)


class HaulItem(ApiModel):
    """Every detection of one food, as one pantry item ready to save."""

    id: str
    name: str
    storage: Storage
    best_before: date | None = None
    source: Source = "detector"
    confidence: float
    count: int = 1
    detection_ids: list[str] = []


class HaulResult(ApiModel):
    items: list[HaulItem]


class HaulBox(ApiModel):
    """Where a food is in the photo, as fractions of its width and height (top-left corner)."""

    x: float
    y: float
    w: float
    h: float


class HaulVisionDetection(ApiModel):
    """One food Gemini found in a haul photo, shaped like the browser detector's detections."""

    id: str
    label: str
    confidence: float
    box: HaulBox


class HaulVisionResult(ApiModel):
    detections: list[HaulVisionDetection]


Fraction = Annotated[float, Field(ge=0, le=1)]
Size = Annotated[float, Field(gt=0, le=1)]


class TrainingBox(ApiModel):
    """One labelled box on a training photo: the top-left corner and size, 0-1 of the photo."""

    label: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    x: Fraction
    y: Fraction
    w: Size
    h: Size


class TrainingSettings(ApiModel):
    """Whether the user's checked haul photos go into the detector's training set (on unless they
    turned it off), and how many of theirs are in it."""

    share: bool
    photo_count: int = 0


class TrainingSettingsUpdate(ApiModel):
    share: bool


class TrainingPhotoSaved(ApiModel):
    id: str


class MealUse(ApiModel):
    label: str
    variant: ChipVariant
    days_left: int | None = None  # so a plan saved in the browser can count down day by day


class IngredientAmount(ApiModel):
    """How much of an ingredient a recipe uses: its measure as written, and as an amount in the
    pantry's units when it could be read ("200g" is 200 g; "to serve" has none)."""

    name: str  # as in Meal.ingredients
    text: str = ""
    quantity: float | None = None
    unit: Unit | None = None


class Meal(ApiModel):
    id: str
    when: str
    meal: MealSlot = "dinner"
    title: str
    uses: list[MealUse]
    ingredients: list[str] = []
    recipe_id: str | None = None  # the TheMealDB recipe it was built from, if any
    image: str | None = None  # that recipe's photo, for the swipe cards
    recipe_url: str | None = None  # that recipe's page, with the full method and measures
    have: list[str] = []  # ingredients already in the pantry
    need: list[str] = []  # ingredients to buy
    steps: list[str] = []  # how to make it
    day: int = 0  # 0 is tonight, 1 tomorrow, and so on
    after_shopping: bool = False  # on or after the next shopping trip
    # Other recipes for the same slot, best first, shown in the swipe deck when this one is
    # skipped. Only meals given a recipe have them; each has none of its own.
    alternatives: list["Meal"] = []
    amounts: list[IngredientAmount] = []  # from TheMealDB's measures, or the AI's own


class CookIngredient(ApiModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    quantity: Quantity | None = None
    unit: Unit | None = None


class CookPreviewIn(ApiModel):
    """The meal that was cooked: its ingredients and, where known, how much of each."""

    ingredients: list[CookIngredient] = Field(max_length=40)


CookAction = Literal["subtract", "use_up", "ask"]


class CookChange(ApiModel):
    """What cooking would do to one pantry item. "subtract" takes `quantity` off it, "use_up"
    uses it all, and "ask" means the amount can't be worked out (the item's amount isn't tracked,
    or the recipe's measure is in other units), so the user says whether it's used up."""

    ingredient: str
    item_id: str
    item_name: str
    action: CookAction
    quantity: float | None = None  # what comes off, in the item's unit
    unit: Unit | None = None
    left: float | None = None  # what's left after, in the item's unit
    # How much of the item there is now, so the user can type what they used when the recipe's
    # amount couldn't be worked out. Both null when the item's amount isn't tracked.
    item_quantity: float | None = None
    item_unit: Unit | None = None


class CookApplyChange(ApiModel):
    item_id: str
    quantity: Quantity | None = None  # take this much off (in the item's unit)
    used_up: bool = False  # or use the whole item


class CookApplyIn(ApiModel):
    changes: list[CookApplyChange] = Field(max_length=40)


class GroceryItem(ApiModel):
    """Something to buy on the next trip, and the pantry food it helps use up."""

    name: str
    helps_use: list[MealUse] = []
    # A small top-up a recipe needs before the shopping trip (recipe_assign.MAX_TOPUP), so it's
    # bought before the trip rather than on it.
    before_trip: bool = False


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


MemberName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class MemberCreate(Preferences):
    """A household member's name and their own preferences (same rules as the account holder's)."""

    name: MemberName


class Member(MemberCreate):
    id: str


def _dinner_every_day() -> list[list[MealSlot]]:
    return [["dinner"] for _ in range(7)]


class MealSchedule(ApiModel):
    """Which meals to plan on each day of the week. `days[0]` is Monday (like date.weekday())
    and each day lists its meals in MEAL_SLOTS order. The default is dinner every day."""

    days: list[list[MealSlot]] = Field(
        default_factory=_dinner_every_day, min_length=7, max_length=7
    )

    @field_validator("days")
    @classmethod
    def _tidy(cls, days: list[list[str]]) -> list[list[str]]:
        tidied = [[slot for slot in MEAL_SLOTS if slot in day] for day in days]
        if not any(tidied):
            raise ValueError("Pick at least one meal to plan")
        return tidied


class ShoppingSettings(ApiModel):
    """How the user shops. `shopping_weekday` is their usual day (0 is Monday), every
    `shopping_every_weeks` weeks (1 to 4; 4 is about once a month). `shopping_on` is a date that
    overrides it for the next trip. With plan_with_groceries off, every meal uses only the
    pantry. `out_of_staples` are the basics (salt, pepper, sugar, water) the user has run out of;
    on a save, null leaves them as they are. "I went shopping" clears them."""

    shopping_weekday: Annotated[int, Field(ge=0, le=6)] | None = None
    shopping_every_weeks: Annotated[int, Field(ge=1, le=MAX_EVERY_WEEKS)] = 1
    shopping_on: date | None = None
    plan_with_groceries: bool = True
    out_of_staples: list[Staple] | None = None

    @field_validator("out_of_staples")
    @classmethod
    def _drop_repeat_staples(cls, values: list[str] | None) -> list[str] | None:
        return None if values is None else list(dict.fromkeys(values))


class ShoppingStatus(ShoppingSettings):
    """The settings plus the next trip worked out from them and the receipts.

    trip_status: "scheduled" (the usual day), "override" (a picked date), "overdue" (the usual day
    passed with no receipt, so the next trip is assumed to be tomorrow), or "none" (no usual day).
    """

    next_trip: date | None = None
    trip_status: TripStatus = "none"
    last_trip: date | None = None


class Me(ApiModel):
    """The signed-in user. `onboarded` is False until they save or skip the first-sign-in prompt.
    `preferences` are the account holder's own; `members` are the other people they cook for."""

    onboarded: bool
    preferences: Preferences
    members: list[Member] = []


class PushKeys(ApiModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscription(ApiModel):
    """What the browser's PushSubscription.toJSON() gives (expirationTime is ignored)."""

    endpoint: str = Field(pattern=r"^https://", max_length=1000)
    keys: PushKeys


class PushUnsubscribe(ApiModel):
    endpoint: str = Field(max_length=1000)


class PushKey(ApiModel):
    """The VAPID public key browsers subscribe with (applicationServerKey)."""

    public_key: str


class MealPlan(ApiModel):
    summary: str
    meals: list[Meal]
    more_days: int = 0
    extras: list[str] = []  # grocery_list names, in the same order
    critic: str = ""
    # What to buy on the next trip, ranked by how soon the food it helps use expires.
    grocery_list: list[GroceryItem] = []
    shopping_on: date | None = None
    plan_with_groceries: bool = True
