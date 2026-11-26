"""Giving recipes to meal slots in code, before the LLM is asked for anything.

The LLM used to be offered the recipes and asked to pick, and it mostly didn't: a real recipe has
a handful of ingredients the pantry lacks, and the model preferred inventing meals from what is
already in the pantry. So the choice is made here, from the ranked recipes (see recipe_ranking):
every slot a recipe can fill gets one, and the LLM only plans the slots left over.

A recipe fits a slot when
- its category suits the meal (breakfasts from TheMealDB's Breakfast category; lunch from
  anything but breakfasts and desserts; dinner from the main dishes, not sides or starters),
- before the shopping trip it is missing no more than MAX_TOPUP items (a small top-up, bought
  before the trip: almost no real recipe is fully covered by a pantry), from the trip on no
  more than MAX_MISSING, and with groceries off nothing at all,
- and the plan's whole shopping list stays within MAX_GROCERIES.
"""

from collections.abc import Collection, Sequence

from app.agents.critic_rules import in_pantry, staples_in
from app.services.mealdb import Recipe

# Real recipes need a few things most pantries lack (spices, stock, herbs): with a typical pantry
# they're missing 4 to 12 items each. These limits keep most recipes usable without a huge list.
MAX_MISSING = 8  # items one recipe may still need
MAX_TOPUP = 2  # items a recipe before the shopping trip may need, bought before the trip
MAX_GROCERIES = 30  # items all the recipes together may add to the shopping list

# TheMealDB categories that don't suit a meal. Lunch takes sides and starters (TheMealDB files
# its soups and salads there: Split Pea Soup is a Side); dinner doesn't, as those also hold breads
# and nibbles (Danish wheat buns, baked brie).
_NOT_FOR = {
    "lunch": {"breakfast", "dessert"},
    "dinner": {"breakfast", "dessert", "side", "starter"},
}


def fits_meal(recipe: Recipe, meal: str) -> bool:
    """Whether a recipe suits a breakfast, lunch or dinner by its TheMealDB category."""
    category = recipe.category.strip().lower()
    if meal == "breakfast":
        return category == "breakfast"
    return category not in _NOT_FOR.get(meal, _NOT_FOR["dinner"])


def missing_items(
    recipe: Recipe, pantry_names: Sequence[str], out_of_staples: Collection[str] = ()
) -> list[str]:
    """The recipe's ingredients the pantry doesn't cover. Staples (salt, pepper, sugar, water)
    don't count unless the household has run out of them."""
    return [
        ingredient
        for ingredient in dict.fromkeys(recipe.ingredients)
        if not in_pantry(ingredient, pantry_names, out_of_staples)
    ]


def uses_pantry_food(recipe: Recipe, pantry_names: Sequence[str]) -> bool:
    """Whether the recipe uses anything from the pantry besides staples, so its card shows at
    least one "uses" chip. (The demo's alternatives included pasta salads that used nothing.)"""
    return any(
        staples_in(ingredient) is None and in_pantry(ingredient, pantry_names)
        for ingredient in recipe.ingredients
    )


def _missing_if_usable(
    recipe: Recipe,
    day: int,
    pantry_names: Sequence[str],
    groceries_from_day: int | None,
    out_of_staples: Collection[str],
    max_missing: int,
    max_topup: int = MAX_TOPUP,
) -> list[str] | None:
    """What the recipe still needs if it can be cooked on `day`, or None if it can't: with
    groceries off it must need nothing, before the shopping trip at most `max_topup`, after it at
    most `max_missing`."""
    missing = missing_items(recipe, pantry_names, out_of_staples)
    if groceries_from_day is None:
        allowed = 0
    elif day < groceries_from_day:
        allowed = max_topup
    else:
        allowed = max_missing
    return missing if len(missing) <= allowed else None


def good_on(
    day: int, pantry_names: Sequence[str], pantry_days: Sequence[int | None] | None
) -> list[str]:
    """The pantry items still within their best-before date on `day` (0 is today): an item with
    2 days left can go in a meal on day 0, 1 or 2, not day 3. Without `pantry_days` (same order as
    the names) every item counts."""
    if pantry_days is None:
        return list(pantry_names)
    return [
        name
        for name, days in zip(pantry_names, pantry_days, strict=False)
        if days is None or days >= day
    ]


def assign_recipes(
    slots: Sequence[tuple[int, str]],
    recipes: Sequence[Recipe],
    pantry_names: Sequence[str],
    groceries_from_day: int | None,
    out_of_staples: Collection[str] = (),
    max_missing: int = MAX_MISSING,
    max_groceries: int = MAX_GROCERIES,
    max_topup: int = MAX_TOPUP,
    pantry_days: Sequence[int | None] | None = None,
) -> dict[tuple[int, str], Recipe]:
    """The recipe for each slot it can fill. `recipes` must be best first and `slots` in time
    order, so the earliest meals get the best recipes (the ones using the food that expires first).

    `groceries_from_day` is the first day a meal may use groceries (None: never). Each recipe is
    used once, and only one that uses some pantry food (a favourite-cuisine Fettuccine Alfredo
    that used none was planned for a demo). A slot nothing fits is left out: the LLM plans it
    from the pantry. With `pantry_days` (days left for each pantry name, same order), food past
    its best-before by a slot's day doesn't count for that slot (see good_on), so chicken that
    expires on Wednesday isn't planned for Thursday.
    """
    assigned: dict[tuple[int, str], Recipe] = {}
    used: set[str] = set()
    to_buy: set[str] = set()
    for day, meal in slots:
        fresh = good_on(day, pantry_names, pantry_days)
        for recipe in recipes:
            if recipe.id in used or not fits_meal(recipe, meal):
                continue
            if not uses_pantry_food(recipe, fresh):
                continue
            missing = _missing_if_usable(
                recipe,
                day,
                fresh,
                groceries_from_day,
                out_of_staples,
                max_missing,
                max_topup,
            )
            if missing is None:
                continue
            if len(to_buy | {m.lower() for m in missing}) > max_groceries:
                continue
            assigned[(day, meal)] = recipe
            used.add(recipe.id)
            to_buy |= {m.lower() for m in missing}
            break
    return assigned


def spare_recipes(
    slots: Sequence[tuple[int, str]],
    recipes: Sequence[Recipe],
    assigned: dict[tuple[int, str], Recipe],
    pantry_names: Sequence[str],
    groceries_from_day: int | None,
    out_of_staples: Collection[str] = (),
    per_slot: int = 2,
    max_missing: int = MAX_MISSING,
    max_topup: int = MAX_TOPUP,
    pantry_days: Sequence[int | None] | None = None,
) -> dict[tuple[int, str], list[Recipe]]:
    """Up to `per_slot` other recipes for each slot that has one, offered when the user skips it.

    They follow the same rules as assign_recipes (meal type, the shopping trip, `max_missing`), but
    not the plan-wide grocery limit: what they need is added only if one is chosen. Each recipe is
    offered for one slot at most, and none that is already planned, so picking alternatives can't
    put the same dish in the plan twice. Slots without a recipe (the LLM's) get none.
    """
    taken = {recipe.id for recipe in assigned.values()}
    spares: dict[tuple[int, str], list[Recipe]] = {}
    for day, meal in slots:
        if (day, meal) not in assigned:
            continue
        fresh = good_on(day, pantry_names, pantry_days)
        picks: list[Recipe] = []
        for recipe in recipes:
            if len(picks) >= per_slot:
                break
            if recipe.id in taken or not fits_meal(recipe, meal):
                continue
            if not uses_pantry_food(recipe, fresh):
                continue  # a swap for a skipped meal should still use some of your food
            usable = _missing_if_usable(
                recipe,
                day,
                fresh,
                groceries_from_day,
                out_of_staples,
                max_missing,
                max_topup,
            )
            if usable is None:
                continue
            picks.append(recipe)
            taken.add(recipe.id)
        if picks:
            spares[(day, meal)] = picks
    return spares
