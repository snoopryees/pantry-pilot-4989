"""Planning loop: pantry -> meal planner (LLM) -> critic (rules) -> back to planner if rejected.

See the architecture diagram in the proposal. The planner is the only LLM step here; the critic
checks ingredients and allergens in code, not in the prompt.
"""

import logging
import re
import time
from datetime import date, timedelta
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError, field_validator, model_validator

from app.agents.critic_rules import (
    STAPLE_NAMES,
    check_plan,
    clash_verb,
    first_clash,
    in_pantry,
    meal_foods,
    staples_in,
)
from app.llm.json_reply import parse_json_object
from app.llm.router import get_llm
from app.models import (
    MEAL_SLOTS,
    ChipVariant,
    GroceryItem,
    IngredientAmount,
    Meal,
    MealPlan,
    MealUse,
)
from app.services.foodtext import words
from app.services.mealdb import Recipe, find_recipes
from app.services.measures import parse_measure
from app.services.recipe_assign import assign_recipes, spare_recipes
from app.services.recipe_ranking import (
    cover_urgent,
    diversify,
    items_to_search,
    pantry_foods,
)

log = logging.getLogger("uvicorn.error")  # shows up in the uvicorn console without extra setup


def _since(started: float) -> float:
    return time.perf_counter() - started


MAX_REVISIONS = 3
PLAN_DAYS = 7
MAX_PROMPT_ITEMS = 40  # keeps the prompt small for the local Ollama model
MAX_CANDIDATE_RECIPES = 30  # recipes kept to fill the slots from (see recipe_assign)
MAX_STEPS = 12  # per meal, so one odd recipe can't fill the screen


class LLMUnavailableError(RuntimeError):
    """No LLM provider could be reached (no usable key, rate limited, Ollama not running)."""


class PlanState(TypedDict, total=False):
    pantry: list[dict]
    restrictions: list[str]
    cuisines: list[str]
    recipes: list[Recipe]  # the recipes given to slots in code, see recipe_assign
    fixed: list["DraftMeal"]  # those meals, as drafts, added to whatever the LLM plans
    llm_slots: list[tuple[int, str]]  # the slots left for the LLM (none: no LLM call)
    spares: dict[tuple[int, str], list[Recipe]]  # other recipes per slot, see spare_recipes
    shopping_day: int | None  # days from today to the next shopping trip, if one is set
    slots: list[tuple[int, str]]  # the (day, meal) pairs to plan, see plan_slots
    plan_with_groceries: bool
    out_of_staples: list[str]  # basics (salt, pepper, sugar, water) the household has run out of
    plan: MealPlan | None
    problems: list[str]
    reply_error: str | None  # why the last LLM reply couldn't be read, so the retry can fix it
    revisions: int


# --- What the LLM must return. The app-facing MealPlan is built from this in code. ---

# The prompt lists "- Chicken thighs (fridge, 3 days left)", and models often copy the whole
# line, which then matches no pantry item and shows up on the meal card.
_PROMPT_NOTE = re.compile(r"\s*\((?:fridge|freezer|pantry)\b[^()]*\)\s*$", re.IGNORECASE)


def _without_prompt_note(names: list[str]) -> list[str]:
    return [_PROMPT_NOTE.sub("", name).strip() for name in names]


class DraftMeal(BaseModel):
    day: int | None = None  # 0 is today. Missing means the meals fill the slots in order.
    meal: str | None = None  # "breakfast", "lunch" or "dinner". Missing means the day's slot.
    when: str = ""  # ignored: the label is built from `day`
    title: str
    ingredients: list[str] = []  # ignored when `recipe_id` is set: the recipe's list is used
    uses: list[str] = []  # pantry item names this meal uses up
    recipe_id: str | None = None  # set in code for a meal given a recipe (recipe_assign)
    steps: list[str] = []  # short method, used when the meal isn't from an offered recipe
    alternative: "DraftMeal | None" = None  # another idea for the same slot, if it's skipped
    # How much of each ingredient ("200 g", "2", "1 tbsp"), keyed by the ingredient as written.
    measures: dict[str, str] = {}

    _clean_names = field_validator("ingredients", "uses")(_without_prompt_note)

    @model_validator(mode="before")
    @classmethod
    def _tidy_measures(cls, data):
        """Measures are a nice-to-have, so a reply never fails over them: a list is matched to the
        ingredients in order, numbers become text, and anything else is dropped."""
        if not isinstance(data, dict) or "measures" not in data:
            return data
        measures = data["measures"]
        if isinstance(measures, list):
            names = data.get("ingredients") or []
            measures = dict(zip(names, measures, strict=False))
        if not isinstance(measures, dict):
            measures = {}
        tidy = {
            str(name): str(text).strip()
            for name, text in measures.items()
            if isinstance(text, (str, int, float)) and str(text).strip()
        }
        return {**data, "measures": tidy}


class DraftGrocery(BaseModel):
    item: str
    uses: list[str] = []  # pantry item names this purchase helps use up

    _clean_names = field_validator("uses")(_without_prompt_note)


class DraftPlan(BaseModel):
    meals: list[DraftMeal]
    groceries: list[DraftGrocery] = []
    extras: list[str] = []  # older reply shape: groceries with no pantry items attached


# --- Helpers ---


def days_left(item: dict, today: date) -> int | None:
    best_before = item.get("best_before")
    if best_before is None:
        return None
    if isinstance(best_before, str):
        best_before = date.fromisoformat(best_before)
    return (best_before - today).days


def chip_variant(days: int | None) -> ChipVariant:
    """Same thresholds as web/src/lib/expiry.js."""
    if days is None:
        return "neutral"
    if days <= 2:
        return "urgent"
    if days <= 4:
        return "soon"
    return "fresh"


def rank_by_expiry(pantry: list[dict], today: date) -> list[dict]:
    """Soonest best-before first; items with no date go last."""

    def key(item: dict) -> tuple[bool, int]:
        days = days_left(item, today)
        return (days is None, days or 0)

    return sorted(pantry, key=key)


def _short_name(name: str) -> str:
    """'Spinach, bagged' -> 'Spinach' for the chip label."""
    return name.split(",")[0].strip()


def _use_chip(item: dict, today: date) -> MealUse:
    days = days_left(item, today)
    label = _short_name(item["name"])
    if days is not None:
        label += f" · {_days_label(days)}"
    return MealUse(label=label, variant=chip_variant(days), days_left=days)


def _use_chips(items: list[dict], today: date) -> list[MealUse]:
    """One chip per food: two pantry rows with the same short name ("Spinach, bagged" from last
    week and "Spinach" from today's receipt, or two bags of the same thing) show once, with the
    soonest date, since that's the one the meal should use up first."""

    def soonest(item: dict) -> tuple[bool, int]:
        days = days_left(item, today)
        return (days is None, days or 0)

    kept: dict[str, dict] = {}
    for item in items:
        key = _short_name(item["name"]).lower()
        if key not in kept or soonest(item) < soonest(kept[key]):
            kept[key] = item
    return [_use_chip(item, today) for item in kept.values()]


def _days_label(days: int) -> str:
    """Same wording as expiryLabel in web/src/lib/expiry.js."""
    if days < 0:
        return "Past date"
    if days == 0:
        return "Today"
    return "1 day" if days == 1 else f"{days} days"


def groceries_from_day(shopping_day: int | None, plan_with_groceries: bool) -> int | None:
    """The first day a meal may use groceries, or None if no meal may.

    Without a shopping date, groceries can be used from tonight (the household buys the few
    extras whenever). With the setting off, every meal uses only what's in the pantry.
    """
    if not plan_with_groceries:
        return None
    return shopping_day or 0


def meal_label(day: int, today: date, meal: str = "dinner") -> str:
    """'Tonight · Dinner', 'Today · Lunch' or 'Thu · Breakfast'."""
    if day == 0:
        return "Tonight · Dinner" if meal == "dinner" else f"Today · {meal.title()}"
    return f"{(today + timedelta(days=day)).strftime('%a')} · {meal.title()}"


def plan_slots(today: date, schedule: list[list[str]] | None = None) -> list[tuple[int, str]]:
    """The (day, meal) pairs to plan over the next PLAN_DAYS days, from the weekly schedule
    (Monday first, like date.weekday()). Today only gets dinner: a plan asked for in the evening
    can't use today's breakfast or lunch. No schedule means dinner every day."""
    slots = []
    for day in range(PLAN_DAYS):
        meals = schedule[(today + timedelta(days=day)).weekday()] if schedule else ["dinner"]
        for meal in MEAL_SLOTS:
            if meal in meals and (day > 0 or meal == "dinner"):
                slots.append((day, meal))
    return slots


def _listed(names: list[str]) -> str:
    """'salt', 'salt and water', 'salt, pepper and water'."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _how_many(count: int) -> str:
    return "this 1 meal" if count == 1 else f"these {count} meals"


def _slot_lines(slots: list[tuple[int, str]], today: date, pantry: list[dict] | None = None) -> str:
    """'- day 0 (tonight): dinner' and '- day 3 (Sat): breakfast, lunch, dinner (gone by then:
    Spinach, Milk)'. Naming what has run out on each day keeps the LLM from planning it there:
    told only "2 days left", it planned day-1 spinach for day 6 and the critic sent back every
    draft of a pantry-only week."""
    by_day: dict[int, list[str]] = {}
    for day, meal in slots:
        by_day.setdefault(day, []).append(meal)
    lines = []
    for day, meals in by_day.items():
        name = "tonight" if day == 0 else (today + timedelta(days=day)).strftime("%a")
        line = f"- day {day} ({name}): {', '.join(meals)}"
        gone = [
            item["name"]
            for item in pantry or []
            if (left := days_left(item, today)) is not None and left < day
        ]
        if gone:
            line += f" (gone by then, don't use: {', '.join(gone)})"
        lines.append(line)
    return "\n".join(lines)


def _last_good_day(meal: DraftMeal, pantry: list[dict], today: date) -> float:
    """The last day this meal's pantry food is all still good: the fewest days left of anything
    in it (infinity when nothing it uses has a date)."""
    days = [
        left
        for item in pantry
        if (left := days_left(item, today)) is not None
        and any(staples_in(x) is None and in_pantry(x, [item["name"]]) for x in meal.ingredients)
    ]
    return min(days) if days else float("inf")


def reorder_by_expiry(meals: list[DraftMeal], pantry: list[dict], today: date) -> list[DraftMeal]:
    """The LLM's meals moved among their own days so the food that runs out first is cooked
    first: for each kind of meal (breakfast, lunch, dinner), the meal whose food expires soonest
    takes the earliest of those slots, and so on (earliest deadline first). The LLM often plans
    day-1 spinach for day 6 even when told not to; this fixes that in code instead of sending
    the whole plan back, and leaves a plan that can't work any order for the critic to catch.
    Meals keep their slot kind, so a breakfast never moves to dinner.
    """
    by_kind: dict[str, list[DraftMeal]] = {}
    for meal in meals:
        if meal.day is not None and meal.meal:
            by_kind.setdefault(meal.meal, []).append(meal)
    moved: dict[int, DraftMeal] = {}
    for kind_meals in by_kind.values():
        days = sorted(meal.day for meal in kind_meals)
        soonest_first = sorted(
            kind_meals, key=lambda meal: (_last_good_day(meal, pantry, today), meal.day)
        )
        for day, meal in zip(days, soonest_first, strict=True):
            moved[id(meal)] = meal.model_copy(update={"day": day}) if meal.day != day else meal
    return [moved.get(id(meal), meal) for meal in meals]


def _find_item(name: str, pantry: list[dict]) -> dict | None:
    wanted = name.strip().lower()
    return next((item for item in pantry if item["name"].strip().lower() == wanted), None)


def build_prompt(
    ranked: list[dict],
    restrictions: list[str],
    problems: list[str],
    today: date,
    cuisines: list[str] | None = None,
    shopping_day: int | None = None,
    plan_with_groceries: bool = True,
    slots: list[tuple[int, str]] | None = None,
    out_of_staples: list[str] | None = None,
    planned: list[str] | None = None,
) -> str:
    slots = slots if slots is not None else plan_slots(today)
    out = [s for s in STAPLE_NAMES if s in (out_of_staples or [])]
    have = [s for s in STAPLE_NAMES if s not in out]
    lines = []
    for item in ranked[:MAX_PROMPT_ITEMS]:
        days = days_left(item, today)
        if days is None:
            when = "no date"
        elif days == 0:
            when = "0 days left: day 0 only"
        else:
            when = f"{days} day{'s' if days != 1 else ''} left: use by day {days}"
        lines.append(f"- {item['name']} ({item['storage']}, {when})")
    pantry_list = "\n".join(lines)

    prompt = f"""You are a meal planner that helps a household waste less food.
Plan exactly {_how_many(len(slots))} over the next {PLAN_DAYS} days, one for each meal listed:
{_slot_lines(slots, today, ranked[:MAX_PROMPT_ITEMS])}
Use the items with the fewest days left first.

Pantry, soonest-expiring first:
{pantry_list}

Rules:
- "day" is the day number above (0 is today) and "meal" is "breakfast", "lunch" or "dinner".
  Plan one meal for each one listed and nothing else. Breakfasts and lunches can be lighter.
- Every ingredient must be either a pantry item or listed in "groceries". A pantry item's name
  is the text before the brackets: write "Chicken thighs", not "Chicken thighs (fridge, ...)".
- "uses" lists the pantry item names (exact) that the meal uses up.
- A pantry item can only go in a meal on or before its last good day: "2 days left" means
  day 0, 1 or 2, never day 3 or later. Put the soonest-expiring food in the earliest meals.
- "measures" says how much of each ingredient one meal for the household uses, keyed by the
  ingredient exactly as written in "ingredients": grams for solid food ("200 g"), ml for liquids
  ("250 ml"), or a count for things bought whole ("2"), since that's how the pantry counts them.
  Leave out anything used only to taste.
- Give every meal one "alternative": a different meal for the same slot, in the same shape
  ("title", "ingredients", "measures", "uses", "steps") and keeping to the same rules, offered if
  the household skips the first. Make it need as little shopping as possible.
- "groceries" is the shopping list for the meals you invent (the app lists what recipes need).
  Keep it short: only things the household must buy. Choose
  groceries that help cook the soonest-expiring pantry food into better meals. For each grocery,
  "uses" lists the pantry item names (exact) it helps use up.
"""
    if have:
        prompt += (
            f"- The kitchen has {_listed(have)}: meals may use them, and they never go in "
            '"groceries".\n'
        )
    if out:
        prompt += (
            f"- The household has run out of {_listed(out)}. A meal that needs it counts it as a "
            "grocery.\n"
        )
    first = groceries_from_day(shopping_day, plan_with_groceries)
    trip = None
    if shopping_day is not None:
        trip_date = today + timedelta(days=shopping_day)
        trip = f"day {shopping_day} ({trip_date.strftime('%A')})"
        prompt += f"- The household goes shopping on {trip}. The groceries are for that trip.\n"
    if first is None:
        prompt += (
            "- Every meal must use only pantry items. Still suggest groceries for the trip, "
            "for meals after this plan.\n"
        )
    elif first > 0:
        prompt += (
            f"- Meals before {trip} must use only pantry items, so cook the food that expires "
            f"before the trip first. From {trip} on, meals may also use the groceries.\n"
        )
    if restrictions:
        prompt += f"- Never use anything containing: {', '.join(restrictions)}.\n"
    if cuisines:
        prompt += (
            f"- The household likes {', '.join(cuisines)} food. Prefer those styles when they "
            "still use up the expiring items.\n"
        )
    if planned:
        prompt += (
            "\nThese meals are already planned from recipes, so don't repeat them. Plan the "
            "meals listed above around the pantry food they leave unused:\n"
        )
        prompt += "\n".join(f"- {line}" for line in planned) + "\n"
    if problems:
        prompt += "\nYour last plan was rejected. Fix these problems:\n"
        prompt += "\n".join(f"- {p}" for p in problems) + "\n"

    prompt += """
Reply with compact JSON only (no indentation, no other text), in exactly this shape:
{"meals": [{"day": 0, "meal": "dinner", "title": "...", "ingredients": ["..."],
            "measures": {"...": "..."}, "uses": ["..."], "steps": ["..."],
            "alternative": {"title": "...", "ingredients": ["..."], "measures": {"...": "..."},
                            "uses": ["..."], "steps": ["..."]}}],
 "groceries": [{"item": "...", "uses": ["..."]}]}
"steps" is 3 to 6 short cooking steps."""
    return prompt


def grocery_list(
    draft: DraftPlan,
    pantry: list[dict],
    today: date,
    shopping_day: int | None,
    before_trip: set[str] | None = None,
) -> list[GroceryItem]:
    """What to buy, ranked by how soon the pantry food each item helps use expires.

    The ranking is done here from the pantry dates, not by the LLM. Pantry food that expires
    before the trip doesn't count: buying something for it on shopping day is too late.
    Groceries that help no dated food go last, in the LLM's order. Top-ups to buy before the
    trip (`before_trip`, lowercase names) come first and are marked.
    """
    before_trip = before_trip or set()
    drafts = list(draft.groceries)
    named = {g.item.strip().lower() for g in drafts}
    for extra in draft.extras:
        if extra.strip().lower() not in named:
            drafts.append(DraftGrocery(item=extra))
            named.add(extra.strip().lower())

    ranked: list[tuple[tuple[bool, bool, int, int], GroceryItem]] = []
    for order, grocery in enumerate(drafts):
        if not grocery.item.strip():
            continue
        topup = grocery.item.strip().lower() in before_trip
        items = []
        for name in grocery.uses:
            item = _find_item(name, pantry)
            if item is None:
                continue
            days = days_left(item, today)
            late = shopping_day is not None and days is not None and days < shopping_day
            if late and not topup:
                continue  # it expires before the trip, so buying for it then is too late
            if all(i["id"] != item["id"] for i in items):
                items.append(item)
        items = rank_by_expiry(items, today)
        dated = [d for i in items if (d := days_left(i, today)) is not None]
        key = (not topup, not dated, min(dated) if dated else 0, order)
        chips = _use_chips(items, today)
        ranked.append(
            (key, GroceryItem(name=grocery.item.strip(), helps_use=chips, before_trip=topup))
        )
    return [grocery for _, grocery in sorted(ranked, key=lambda pair: pair[0])]


def to_meal_plan(
    draft: DraftPlan,
    pantry: list[dict],
    today: date,
    shopping_day: int | None = None,
    plan_with_groceries: bool = True,
    recipes: list[Recipe] | None = None,
    slots: list[tuple[int, str]] | None = None,
    out_of_staples: list[str] | None = None,
    spares: dict[tuple[int, str], list[Recipe]] | None = None,
) -> MealPlan:
    """Turn the LLM's draft into the app's MealPlan.

    Day counts, chip colours, meal labels and the grocery ranking come from the pantry data and
    the shopping date, never from the LLM. A recipe id the LLM made up (not one we offered) is
    dropped, so a meal never shows another dish's photo. Only the scheduled meals (`slots`) are
    kept: a meal for a slot that isn't scheduled, or a second meal for a filled slot, is dropped.
    A staple the household is out of that a meal needs goes on the grocery list here, in code.
    A meal given a recipe carries its slot's `spares` as `alternatives`, built the same way.
    """
    out = set(out_of_staples or [])
    slots = slots if slots is not None else plan_slots(today)
    open_slots = list(slots)
    offered = {rec.id: rec for rec in recipes or []}
    pantry_names = [item["name"] for item in pantry]
    meals = []
    used_ids: set[str] = set()
    for i, draft_meal in enumerate(draft.meals, start=1):
        slot = _pick_slot(draft_meal, i, slots, open_slots)
        if slot is None:
            continue
        open_slots.remove(slot)
        day, meal = slot
        source = offered.get(draft_meal.recipe_id or "")
        built, used = _build_meal(
            f"meal{i}", draft_meal, source, slot, pantry, pantry_names, today, shopping_day, out
        )
        used_ids.update(item["id"] for item in used)
        if source:
            built.alternatives = [
                _build_meal(
                    f"meal{i}-alt{k}",
                    DraftMeal(title=spare.title, recipe_id=spare.id),
                    spare,
                    slot,
                    pantry,
                    pantry_names,
                    today,
                    shopping_day,
                    out,
                )[0]
                for k, spare in enumerate((spares or {}).get(slot, []), start=1)
            ]
        elif draft_meal.alternative:
            built.alternatives = [
                _build_meal(
                    f"meal{i}-alt1",
                    draft_meal.alternative,
                    None,
                    slot,
                    pantry,
                    pantry_names,
                    today,
                    shopping_day,
                    out,
                )[0]
            ]
        meals.append(built)
    meals.sort(key=lambda meal: (meal.day, MEAL_SLOTS.index(meal.meal)))

    expiring = [i for i in pantry if (d := days_left(i, today)) is not None and d <= PLAN_DAYS]
    used_expiring = sum(1 for item in expiring if item["id"] in used_ids)
    if expiring:
        summary = f"Uses {used_expiring} of the {len(expiring)} items expiring this week"
    else:
        summary = f"{len(meals)} meals from what you have"
    draft, topups = _list_recipe_needs(draft, meals, pantry, shopping_day, plan_with_groceries)
    needed = {s for meal in meals for x in meal.ingredients for s in (staples_in(x) or set()) & out}
    if needed:
        listed = {g.item.strip().lower() for g in draft.groceries} | {
            e.strip().lower() for e in draft.extras
        }
        extra = [DraftGrocery(item=s.title()) for s in sorted(needed) if s not in listed]
        draft = draft.model_copy(update={"groceries": [*draft.groceries, *extra]})
    groceries = grocery_list(draft, pantry, today, shopping_day, topups)
    return MealPlan(
        summary=summary,
        meals=meals,
        extras=[g.name for g in groceries],
        grocery_list=groceries,
        shopping_on=None if shopping_day is None else today + timedelta(days=shopping_day),
        plan_with_groceries=plan_with_groceries,
    )


def _loose_measure(ingredient: str, measures: dict[str, str]) -> str:
    """The measure whose key and the ingredient share all of one side's words, or ""."""
    wanted = set(words(ingredient))
    for key, text in measures.items():
        have = set(words(key))
        if wanted and have and (have <= wanted or wanted <= have):
            return text
    return ""


def _build_meal(
    meal_id: str,
    draft_meal: DraftMeal,
    source: Recipe | None,
    slot: tuple[int, str],
    pantry: list[dict],
    pantry_names: list[str],
    today: date,
    shopping_day: int | None,
    out: set[str],
) -> tuple[Meal, list[dict]]:
    """One meal for a slot, and the pantry items it uses up.

    A recipe is shown as TheMealDB wrote it: its own ingredients, steps and photo. (The LLM used to
    write the ingredient list itself and dropped everything not in the pantry, so a meal looked
    cookable when it wasn't.) A meal the LLM invented keeps its own ingredients and steps.
    Only pantry food still within its best-before date on the meal's day counts as had: food past
    it by then is something to buy.
    """
    day, meal = slot
    pantry = [item for item in pantry if (d := days_left(item, today)) is None or d >= day]
    pantry_names = [item["name"] for item in pantry]
    amounts: list[IngredientAmount] = []
    if source and source.ingredients:
        ingredients = list(dict.fromkeys(ing.capitalize() for ing in source.ingredients))
        measures = dict(zip(source.ingredients, source.measures, strict=False))
        for ingredient in source.ingredients:
            text = measures.get(ingredient, "")
            quantity, unit = parse_measure(text)
            amounts.append(
                IngredientAmount(
                    name=ingredient.capitalize(), text=text, quantity=quantity, unit=unit
                )
            )
        # For each ingredient, the soonest-expiring pantry item that is that food, as the Cook
        # sheet takes it: "Milk" shows Milk 2% (4 days), not also a chocolate milk (5 days).
        used = []
        soonest_first = rank_by_expiry(pantry, today)
        for ing in ingredients:
            if staples_in(ing) is not None:
                continue
            item = next((it for it in soonest_first if in_pantry(ing, [it["name"]])), None)
            if item is not None and all(item["id"] != it["id"] for it in used):
                used.append(item)
    else:
        ingredients = draft_meal.ingredients
        used = [it for name in draft_meal.uses if (it := _find_item(name, pantry))]
        # The LLM's own measures, matched to its ingredients whatever their case. A key that
        # isn't written exactly like the ingredient ("pork" for "Ground pork") still counts when
        # one name's words contain the other's.
        measures = {name.strip().lower(): text for name, text in draft_meal.measures.items()}
        for ingredient in ingredients:
            text = measures.get(ingredient.strip().lower(), "") or _loose_measure(
                ingredient, measures
            )
            if text:
                quantity, unit = parse_measure(text)
                amounts.append(
                    IngredientAmount(name=ingredient, text=text, quantity=quantity, unit=unit)
                )
    steps = list(source.steps) if source and source.steps else draft_meal.steps
    built = Meal(
        id=meal_id,
        when=meal_label(day, today, meal),
        meal=meal,
        title=draft_meal.title,
        uses=_use_chips(used, today),
        ingredients=ingredients,
        day=day,
        after_shopping=shopping_day is not None and day >= shopping_day,
        recipe_id=source.id if source else None,
        image=(source.image or None) if source else None,
        recipe_url=source.url if source else None,
        have=[x for x in ingredients if in_pantry(x, pantry_names, out)],
        need=[x for x in ingredients if not in_pantry(x, pantry_names, out)],
        steps=steps[:MAX_STEPS],
        amounts=amounts,
    )
    return built, used


def _list_recipe_needs(
    draft: DraftPlan,
    meals: list[Meal],
    pantry: list[dict],
    shopping_day: int | None,
    plan_with_groceries: bool,
) -> tuple[DraftPlan, set[str]]:
    """Put what a meal still needs on the grocery list, in code, so the list matches the meal that
    is shown, and return the names to buy before the trip (lowercase). A recipe meal before the
    shopping trip may need a small top-up (recipe_assign.MAX_TOPUP), which is marked to buy before
    the trip. A meal the LLM wrote, from the trip on, gets the pantry food it uses that's past
    its best-before by that day bought fresh, like a recipe meal, rather than the critic sending
    the whole plan back for it (that made a plan take 3 minutes). Anything else an LLM meal needs
    must be on the LLM's own grocery list, so the critic still catches one it forgot. Before the
    trip an LLM meal gets nothing listed: it must use only what's still good then. With groceries
    off nothing is listed. Staples are handled apart.
    """
    first = groceries_from_day(shopping_day, plan_with_groceries)
    if first is None:
        return draft, set()
    listed = {g.item.strip().lower() for g in draft.groceries} | {
        e.strip().lower() for e in draft.extras
    }
    added: list[DraftGrocery] = []
    topups: set[str] = set()
    every_name = [item["name"] for item in pantry]
    for meal in meals:
        if not meal.recipe_id and meal.day < first:
            continue  # an LLM meal before the trip may only use what's in the pantry then
        # The pantry food this meal uses up, so the grocery is ranked by how soon that expires.
        labels = {use.label.split(" \u00b7 ")[0] for use in meal.uses}
        helps = [item["name"] for item in pantry if _short_name(item["name"]) in labels]
        for ingredient in meal.need:
            if staples_in(ingredient) is not None or ingredient.lower() in listed:
                continue
            if not meal.recipe_id and not in_pantry(ingredient, every_name):
                continue  # not pantry food gone off: the LLM's own grocery list must have it
            if in_pantry(ingredient, sorted(listed)):
                continue  # already on the list under a slightly different name ("baby spinach")
            listed.add(ingredient.lower())
            added.append(DraftGrocery(item=ingredient, uses=helps))
            if meal.day < first:
                topups.add(ingredient.lower())
    if not added:
        return draft, topups
    return draft.model_copy(update={"groceries": [*draft.groceries, *added]}), topups


def _pick_slot(
    draft_meal: DraftMeal,
    position: int,
    slots: list[tuple[int, str]],
    open_slots: list[tuple[int, str]],
) -> tuple[int, str] | None:
    """The (day, meal) slot a drafted meal fills, or None to drop it.

    A meal with no day takes the slot at its position in the list (older replies were one dinner a
    day, in order). A meal with a day but no recognisable meal takes that day's first open slot.
    """
    if draft_meal.day is None:
        slot = slots[position - 1] if position <= len(slots) else None
        return slot if slot in open_slots else None
    meal = (draft_meal.meal or "").strip().lower()
    if meal in MEAL_SLOTS:
        slot = (draft_meal.day, meal)
        return slot if slot in open_slots else None
    return next((s for s in open_slots if s[0] == draft_meal.day), None)


# --- Graph nodes ---


def planner(state: PlanState) -> PlanState:
    """Ask the LLM to plan the slots no recipe was given to, using the soonest-expiring food first.

    TheMealDB recipes were already given to the slots they fit, in code (run_planner), and arrive
    as `fixed` meals; the LLM is only asked about the rest, with those meals named so it doesn't
    repeat them. With nothing left for it, there is no LLM call at all. Restrictions are listed in
    the prompt, but the critic is what enforces them.
    """
    today = date.today()
    pantry = state.get("pantry", [])
    shopping_day = state.get("shopping_day")
    plan_with_groceries = state.get("plan_with_groceries", True)
    fixed = state.get("fixed", [])
    slots = state.get("slots")
    llm_slots = state.get("llm_slots", slots)
    revisions = state.get("revisions", 0) + 1

    def plan_from(draft: DraftPlan) -> MealPlan:
        return to_meal_plan(
            draft,
            pantry,
            today,
            shopping_day,
            plan_with_groceries,
            state.get("recipes", []),
            slots,
            state.get("out_of_staples", []),
            state.get("spares"),
        )

    if llm_slots is not None and not llm_slots:
        log.info("planner attempt %d: every meal has a recipe, no LLM call", revisions)
        return {
            "plan": plan_from(DraftPlan(meals=list(fixed))),
            "revisions": revisions,
            "reply_error": None,
        }

    ranked = rank_by_expiry(pantry, today)
    by_title = {meal.recipe_id: meal.title for meal in fixed}
    planned = [
        f"{meal_label(meal.day, today, meal.meal or 'dinner')}: {by_title[meal.recipe_id]}"
        for meal in fixed
        if meal.day is not None
    ]
    prompt = build_prompt(
        ranked,
        state.get("restrictions", []),
        state.get("problems", []),
        today,
        state.get("cuisines", []),
        shopping_day,
        plan_with_groceries,
        llm_slots,
        state.get("out_of_staples", []),
        planned,
    )

    llm = get_llm()
    started = time.perf_counter()
    try:
        reply = llm.invoke(prompt)
    except Exception as err:  # every provider failed; the router already tried the fallbacks
        log.warning("planner attempt %d: LLM failed after %.1fs", revisions, _since(started))
        raise LLMUnavailableError(f"{type(err).__name__}: {err}") from err
    log.info("planner attempt %d: LLM replied in %.1fs", revisions, _since(started))

    try:
        # .text joins the text blocks and skips Gemma's reasoning ("thinking") blocks.
        draft = DraftPlan.model_validate(parse_json_object(reply.text))
    except (ValueError, ValidationError) as err:
        # Bad JSON or the wrong shape: hand back what we have so the critic sends it round again,
        # with the reason, so the next prompt can tell the model what to fix. The recipe meals
        # (or an earlier attempt's meals) are kept: a plan with a warning beats a blank.
        previous = state.get("plan")
        recipes_only = plan_from(DraftPlan(meals=list(fixed))) if fixed else None
        empty = (
            previous or recipes_only or MealPlan(summary="Couldn't make a plan this time", meals=[])
        )
        reason = " ".join(str(err).split())[:300]
        log.warning("planner attempt %d: unreadable reply (%s)", revisions, reason)
        return {
            "plan": empty,
            "revisions": revisions,
            "reply_error": f"your reply wasn't JSON in the required shape ({reason})",
        }

    # The LLM's meals are its own: recipes are only given out in code, so a recipe id it sends
    # is dropped. An older reply shape has no day: those meals fill the LLM's slots in order.
    meals = []
    for position, meal in enumerate(draft.meals):
        changes: dict = {"recipe_id": None}
        if meal.alternative:
            changes["alternative"] = meal.alternative.model_copy(
                update={"recipe_id": None, "alternative": None}
            )
        if meal.day is None and llm_slots and position < len(llm_slots):
            changes |= {"day": llm_slots[position][0], "meal": llm_slots[position][1]}
        meals.append(meal.model_copy(update=changes))
    # Food that runs out first goes in the earliest of the LLM's slots (see reorder_by_expiry).
    meals = reorder_by_expiry(meals, pantry, today)
    # The recipe meals go first, so they keep their slots.
    draft = draft.model_copy(update={"meals": [*fixed, *meals]})
    return {"plan": plan_from(draft), "revisions": revisions, "reply_error": None}


def critic(state: PlanState) -> PlanState:
    """Check ingredients, allergens and the shopping day in code. Problems send the plan back."""
    plan = state["plan"]
    names = [item["name"] for item in state.get("pantry", [])]
    today = date.today()
    pantry_days = [days_left(item, today) for item in state.get("pantry", [])]
    first = groceries_from_day(state.get("shopping_day"), state.get("plan_with_groceries", True))
    restrictions = state.get("restrictions", [])
    out = state.get("out_of_staples", [])
    # An alternative the LLM wrote that breaks a rule is just dropped: it's only a spare, so it
    # isn't worth sending the whole plan back. TheMealDB alternatives were checked when chosen.
    for meal in plan.meals:
        if meal.recipe_id or not meal.alternatives:
            continue
        meal.alternatives = [
            alt
            for alt in meal.alternatives
            if not check_plan(
                plan.model_copy(update={"meals": [alt]}),
                names,
                restrictions,
                first,
                out,
                pantry_days,
            )
        ]
    problems = check_plan(plan, names, restrictions, first, out, pantry_days)
    if not plan.meals:
        problems.insert(0, state.get("reply_error") or "the plan has no meals")
    elif state.get("reply_error"):
        problems.insert(0, state["reply_error"])
    if problems:
        log.warning("critic rejected the plan (%d): %s", len(problems), "; ".join(problems[:5]))
        plan.critic = f"Could not confirm this plan: {'; '.join(problems[:3])}"
        return {"problems": problems, "plan": plan}

    if first is None:
        checked = "Checked: every meal uses only what's in your pantry"
    elif first > 0:
        checked = (
            "Checked: meals before your shopping trip use only what you have, "
            "and every ingredient is in your pantry or list"
        )
    else:
        checked = "Checked: every ingredient is in your pantry or list"
    if state.get("restrictions"):
        checked += ", and none match your allergies or diet"
    plan.critic = checked + "."
    return {"problems": problems, "plan": plan}


def route_after_critic(state: PlanState) -> str:
    if state.get("problems") and state.get("revisions", 0) < MAX_REVISIONS:
        return "planner"
    return END


def build_graph():
    graph = StateGraph(PlanState)
    graph.add_node("planner", planner)
    graph.add_node("critic", critic)
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "critic")
    graph.add_conditional_edges("critic", route_after_critic, ["planner", END])
    return graph.compile()


_graph = build_graph()


def drop_unsafe(plan: MealPlan, restrictions: list[str]) -> MealPlan:
    """The plan without any meal or grocery that breaks an allergy or diet.

    The critic sends such a plan back to the LLM, but after the last try the plan is returned
    anyway, and allergies and diets are hard rules: a meal that breaks one is never shown. What
    was left out is said in the critic note.
    """
    if not restrictions:
        return plan
    kept, notes = [], []
    for meal in plan.meals:
        clash = first_clash(meal_foods(meal), restrictions)
        if clash:
            notes.append(f'"{meal.title}" {clash_verb(clash)} {clash}')
        else:
            meal.alternatives = [
                alt for alt in meal.alternatives if not first_clash(meal_foods(alt), restrictions)
            ]
            kept.append(meal)
    groceries = [g for g in plan.grocery_list if first_clash([g.name], restrictions) is None]
    dropped = [g.name for g in plan.grocery_list if g not in groceries]
    if not notes and not dropped:
        return plan
    left_out = []
    if notes:
        meals = "meal" if len(notes) == 1 else "meals"
        left_out.append(f"{len(notes)} {meals} ({'; '.join(notes)})")
    if dropped:
        left_out.append(f"{', '.join(dropped)} from the grocery list")
    note = f"Left out {' and '.join(left_out)}: they don't fit your household's allergies or diet."
    summary = plan.summary
    if not kept:
        summary = "No meals fit everyone's allergies and diet this time. Try again."
    return plan.model_copy(
        update={
            "meals": kept,
            "grocery_list": groceries,
            "extras": [g.name for g in groceries],
            "summary": summary,
            "critic": f"{plan.critic} {note}".strip(),
        }
    )


def suitable_recipes(
    recipes: list[Recipe], restrictions: list[str] | None, foods: list | None = None
) -> list[Recipe]:
    """The recipes to give out to slots: those that break an allergy or diet are removed, and the
    rest keep find_recipes' order (best score first), except that no more than MAX_PER_CATEGORY
    come from one category, so the list isn't twelve chicken dishes. With `foods` (the pantry as
    recipe_ranking.pantry_foods gives it), every urgent food that some recipe uses gets one in the
    list.

    The filter is plain code, like the critic, so a recipe that breaks a rule is never given out. It
    runs before the list is cut to MAX_CANDIDATE_RECIPES, so filtered recipes don't leave it short.
    """
    fits = [
        rec
        for rec in recipes
        if first_clash([rec.title, *rec.ingredients], restrictions or []) is None
    ]
    # Breakfast recipes are kept apart: there are few of them, they fill only breakfast slots,
    # and they rarely use the expiring food, so the cut would otherwise drop them all.
    breakfasts = [rec for rec in fits if rec.category.strip().lower() == "breakfast"]
    mains = [rec for rec in fits if rec not in breakfasts]
    if foods:
        mains = cover_urgent(mains, MAX_CANDIDATE_RECIPES, foods)
    mains = diversify(mains, MAX_CANDIDATE_RECIPES, lambda rec: rec.category.lower())
    return [*mains, *breakfasts]


def run_planner(
    pantry: list[dict],
    restrictions: list[str] | None = None,
    cuisines: list[str] | None = None,
    shopping_on: date | None = None,
    plan_with_groceries: bool = True,
    schedule: list[list[str]] | None = None,
    out_of_staples: list[str] | None = None,
) -> MealPlan:
    """Plan the week. `shopping_on` is the next shopping trip; a date in the past is ignored.
    `schedule` is which meals to plan on each weekday, Monday first (None is dinner every day).
    `out_of_staples` are the basics (salt, pepper, sugar, water) the user has run out of.

    Food past its best-before date is left out: the user hasn't said it's still good (that answer
    moves its date to tomorrow), so it may be on its way to the bin."""
    today = date.today()
    shopping_day = None
    if shopping_on is not None and shopping_on >= today:
        shopping_day = (shopping_on - today).days
    slots = plan_slots(today, schedule)
    stocked = pantry
    pantry = [item for item in pantry if (days := days_left(item, today)) is None or days >= 0]
    empty = None
    if not stocked:
        empty = "Add food to your pantry to get a meal plan"
    elif not pantry:
        empty = "Everything in your pantry is past its best-before date. Check it on Home first"
    elif not slots:
        empty = "No meals to plan this week. Pick which meals to plan on the Profile tab"
    if empty:  # nothing to plan, so don't spend an LLM call
        return MealPlan(
            summary=empty,
            meals=[],
            shopping_on=None if shopping_day is None else shopping_on,
            plan_with_groceries=plan_with_groceries,
        )
    # Fetch recipes once, not on every retry. No internet means no recipes, not an error.
    started = time.perf_counter()
    ranked = rank_by_expiry(pantry, today)
    names = [item["name"] for item in ranked]
    days = [days_left(item, today) for item in ranked]
    log.info("plan: searching recipes for the %d soonest items", items_to_search(days))
    recipes = suitable_recipes(
        find_recipes(
            names,
            cuisines=cuisines or [],
            days_left=days,
            categories=["Breakfast"] if any(meal == "breakfast" for _, meal in slots) else [],
            limit=None,
        ),
        restrictions,
        pantry_foods(names, days),
    )
    assigned = assign_recipes(
        slots,
        recipes,
        names,
        groceries_from_day(shopping_day, plan_with_groceries),
        out_of_staples or [],
        pantry_days=days,
    )
    fixed = [
        DraftMeal(day=day, meal=meal, title=recipe.title, recipe_id=recipe.id)
        for (day, meal), recipe in assigned.items()
    ]
    spares = spare_recipes(
        slots,
        recipes,
        assigned,
        names,
        groceries_from_day(shopping_day, plan_with_groceries),
        out_of_staples or [],
        pantry_days=days,
    )
    log.info(
        "plan: %d recipes found in %.1fs, %d of %d meals from recipes",
        len(recipes),
        _since(started),
        len(assigned),
        len(slots),
    )
    result = _graph.invoke(
        {
            "pantry": pantry,
            "restrictions": restrictions or [],
            "cuisines": cuisines or [],
            "recipes": [*assigned.values(), *(r for picks in spares.values() for r in picks)],
            "spares": spares,
            "fixed": fixed,
            "llm_slots": [slot for slot in slots if slot not in assigned],
            "shopping_day": shopping_day,
            "plan_with_groceries": plan_with_groceries,
            "slots": slots,
            "out_of_staples": out_of_staples or [],
            "revisions": 0,
        }
    )
    log.info(
        "plan: done in %.1fs, %d planner attempt(s)", _since(started), result.get("revisions", 0)
    )
    if not result["plan"].meals:
        # Every attempt was unreadable. An error with "Try again" beats a blank screen.
        raise LLMUnavailableError(result.get("reply_error") or "the planner returned no meals")
    # Allergies and diets are hard rules: whatever still breaks one after the last try goes.
    return drop_unsafe(result["plan"], restrictions or [])
