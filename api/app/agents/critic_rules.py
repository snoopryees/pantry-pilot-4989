"""The critic's checks, in plain Python so the LLM can't talk its way past them.

Ingredient matching is strict on purpose: "chicken breast" is not covered by "Chicken thighs".
Allergen and diet matching looks for known ingredient words (ALLERGENS, DIETS). A restriction in
neither is matched as a literal word, so it only catches ingredients named that way.
"""

from collections.abc import Collection, Sequence

from app.models import MealPlan, Preferences
from app.services.foodtext import FoodName, covers, food_name, words

_TREE_NUTS = {
    "almond",
    "brazil nut",
    "cashew",
    "hazelnut",
    "macadamia",
    "pecan",
    "pine nut",
    "pistachio",
    "walnut",
}
_DAIRY = {
    "butter",
    "buttermilk",
    "cheddar",
    "cheese",
    "brie",
    "cream",
    "feta",
    "ghee",
    "gouda",
    "halloumi",
    "mascarpone",
    "milk",
    "mozzarella",
    "paneer",
    "parmesan",
    "ricotta",
    "whey",
    "yogurt",
    "yoghurt",
}
_GLUTEN = {
    "barley",
    "bread",
    "bun",
    "couscous",
    "flour",
    "noodle",
    "pasta",
    "penne",
    "rye",
    "soy sauce",
    "spaghetti",
    "tortilla",
    "wheat",
}
_SHELLFISH = {"clam", "crab", "lobster", "mussel", "oyster", "prawn", "scallop", "shrimp"}
_FISH = {"anchovy", "cod", "fish", "halibut", "salmon", "sardine", "tilapia", "trout", "tuna"}
_PORK = {
    "bacon",
    "chorizo",
    "ham",
    "lard",
    "pancetta",
    "pepperoni",
    "pork",
    "prosciutto",
    "salami",
}
_BEEF = {"beef", "brisket", "oxtail", "sirloin", "veal"}
_MEAT = (
    _PORK
    | _BEEF
    | {
        "chicken",
        "duck",
        "goat",
        "hot dog",
        "lamb",
        "meat",
        "meatball",
        "sausage",
        "steak",
        "turkey",
        "venison",
    }
)
_ALCOHOL = {
    "beer",
    "bourbon",
    "brandy",
    "mirin",
    "rum",
    "sake",
    "sherry",
    "vodka",
    "whiskey",
    "wine",
}

# Plant-based names that contain a dairy word but aren't dairy.
_NOT_DAIRY = (
    "almond butter",
    "almond milk",
    "cashew milk",
    "cocoa butter",
    "coconut cream",
    "coconut milk",
    "oat milk",
    "peanut butter",
    "soy milk",
)


def _normalize(text: str) -> str:
    return " ".join(words(text))


def _normalized_set(words: set[str]) -> set[str]:
    return {_normalize(word) for word in words}


ALLERGENS: dict[str, set[str]] = {
    "peanut": {"peanut"},
    "tree nut": _normalized_set(_TREE_NUTS),
    "nut": _normalized_set(_TREE_NUTS | {"peanut"}),
    "dairy": _normalized_set(_DAIRY),
    "milk": _normalized_set(_DAIRY),
    "lactose": _normalized_set(_DAIRY),
    "egg": _normalized_set({"egg", "mayo", "mayonnaise"}),
    "gluten": _normalized_set(_GLUTEN),
    "wheat": _normalized_set(_GLUTEN),
    "soy": _normalized_set({"edamame", "miso", "soy", "soya", "tempeh", "tofu"}),
    "fish": _normalized_set(_FISH),
    "shellfish": _normalized_set(_SHELLFISH),
    "sesame": _normalized_set({"sesame", "tahini"}),
    "mustard": _normalized_set({"dijon", "mustard"}),
}

_VEGETARIAN = _MEAT | _FISH | _SHELLFISH | {"gelatin", "fish sauce", "oyster sauce"}
DIETS: dict[str, set[str]] = {
    "vegetarian": _normalized_set(_VEGETARIAN),
    "vegan": _normalized_set(_VEGETARIAN | _DAIRY | {"egg", "honey", "mayo", "mayonnaise"}),
    "pescatarian": _normalized_set(_MEAT),
    # Word matching can spot pork and alcohol, not how meat was slaughtered.
    "halal": _normalized_set(_PORK | _ALCOHOL | {"gelatin"}),
    "no pork": _normalized_set(_PORK),
    "no beef": _normalized_set(_BEEF),
}

# Removed from the text before matching these keys, because they only look like a match.
_NOT_ALCOHOL = ("wine vinegar",)
_EXCEPTIONS: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(("dairy", "milk", "lactose", "vegan"), _NOT_DAIRY),
    "halal": _NOT_ALCOHOL,
}
_EXCEPTIONS_NORMALIZED = {
    key: tuple(_normalize(name) for name in names) for key, names in _EXCEPTIONS.items()
}
_RULES = {**ALLERGENS, **DIETS}


def _contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


def _has_allergen(ingredient: str, restriction: str) -> bool:
    text = _normalize(ingredient)
    key = _normalize(restriction)
    for name in _EXCEPTIONS_NORMALIZED.get(key, ()):
        text = f" {text} ".replace(f" {name} ", " ").strip()
    return any(_contains(text, word) for word in _RULES.get(key, {key}))


# Basics every kitchen is assumed to have (Staple in app/models.py), by the names recipes use.
# Only these exact phrases count: "brown sugar" or "bell pepper" are real ingredients.
STAPLE_NAMES: dict[str, set[str]] = {
    "salt": {"salt", "sea salt", "kosher salt", "table salt"},
    "pepper": {"pepper", "black pepper", "white pepper"},
    "sugar": {"sugar", "white sugar", "granulated sugar", "caster sugar"},
    "water": {"water", "cold water", "warm water", "hot water", "boiling water", "ice water"},
}
_STAPLE_OF = {
    _normalize(phrase): staple for staple, phrases in STAPLE_NAMES.items() for phrase in phrases
}
# Amounts and wording around a staple: "1 tsp salt", "freshly ground black pepper to taste".
_STAPLE_FILLER = {
    *words("a some pinch dash to taste freshly ground fine coarse cracked of for seasoning"),
    *words("tsp tbsp teaspoon tablespoon cup ml l g handful splash"),
}


def staples_in(ingredient: str) -> set[str] | None:
    """The staples an ingredient is made of ("Salt and pepper" -> salt, pepper), or None if it's
    anything more than staples."""
    text = _normalize(ingredient).split()
    kept = [w for w in text if w not in _STAPLE_FILLER and not w.isdigit() and w != "and"]
    found: set[str] = set()
    i = 0
    while i < len(kept):  # longest phrase first: "black pepper" before "pepper"
        two, one = " ".join(kept[i : i + 2]), kept[i]
        if i + 1 < len(kept) and two in _STAPLE_OF:
            found.add(_STAPLE_OF[two])
            i += 2
        elif one in _STAPLE_OF:
            found.add(_STAPLE_OF[one])
            i += 1
        else:
            return None  # something that isn't a staple, like "brown sugar"
    return found or None


def _is_stocked(ingredient: str, stock: list[FoodName]) -> bool:
    """Whether something in `stock` is the food this ingredient asks for (foodtext.covers), so
    potato chips don't count as potatoes."""
    needed = food_name(ingredient)
    return any(covers(item, needed) for item in stock)


def in_pantry(
    ingredient: str, pantry_names: list[str], out_of_staples: Collection[str] = ()
) -> bool:
    """Whether the pantry covers this ingredient, by the critic's strict word match. Staples the
    user hasn't run out of always count."""
    staples = staples_in(ingredient)
    if staples is not None:
        return not staples & set(out_of_staples)
    return _is_stocked(ingredient, [food_name(name) for name in pantry_names])


def restrictions_for(preferences: Preferences) -> list[str]:
    """Everything the critic must keep out of a plan: allergies, custom allergies and diets."""
    return [*preferences.allergies, *preferences.custom_allergies, *preferences.diets]


def clash_verb(restriction: str) -> str:
    """How a clash reads: a meal "contains" an allergen but "doesn't fit" a diet."""
    return "doesn't fit" if _normalize(restriction) in DIETS else "contains"


def meal_foods(meal) -> list[str]:
    """Everything in a meal that a restriction is checked against: its title, ingredients and
    the steps the LLM wrote. A TheMealDB recipe's own steps aren't: the recipe was filtered
    before it was given out, and the LLM couldn't change them anyway."""
    return [meal.title, *meal.ingredients, *([] if meal.recipe_id else meal.steps)]


def first_clash(foods: list[str], restrictions: list[str]) -> str | None:
    """The first restriction any of these foods breaks, or None if they all fit."""
    for restriction in restrictions:
        if any(_has_allergen(food, restriction) for food in foods):
            return restriction
    return None


def check_plan(
    plan: MealPlan,
    pantry_names: list[str],
    restrictions: list[str],
    groceries_from_day: int | None = 0,
    out_of_staples: Collection[str] = (),
    pantry_days: Sequence[int | None] | None = None,
) -> list[str]:
    """Return every problem with the plan. An empty list means it passed.

    With `pantry_days` (days left for each pantry name, same order), a meal can only use pantry
    food still within its best-before date on the meal's day: chicken with 2 days left can go in
    a meal on day 2, not day 3. Bought fresh from the grocery list, it can.

    Meals before `groceries_from_day` (the shopping trip) may use only the pantry. None means no
    meal may use the grocery list. Staples (salt, pepper, sugar, water) count as in the pantry,
    except those in `out_of_staples`, which must come from the grocery list like anything else.
    """
    pantry_stock = [food_name(name) for name in pantry_names]
    by_day: dict[int, list[FoodName]] = {}

    def stock_on(day: int) -> list[FoodName]:
        if pantry_days is None:
            return pantry_stock
        if day not in by_day:
            by_day[day] = [
                stock
                for stock, days in zip(pantry_stock, pantry_days, strict=False)
                if days is None or days >= day
            ]
        return by_day[day]

    grocery_stock = [food_name(name) for name in plan.extras]
    # Small top-ups a recipe meal may buy before the trip (GroceryItem.before_trip).
    topup_stock = [food_name(g.name) for g in plan.grocery_list if g.before_trip]
    problems: list[str] = []
    flagged: set[str] = set()  # foods already reported in a meal, so a grocery isn't said twice

    for meal in plan.meals:
        if not meal.ingredients:
            problems.append(f'"{meal.title}" lists no ingredients to check')
        # Steps the LLM wrote are checked too ("top with peanuts"), see meal_foods.
        for restriction in restrictions:
            for food in meal_foods(meal):
                if _has_allergen(food, restriction):
                    problems.append(
                        f'"{meal.title}" {clash_verb(restriction)} {restriction}: {food}'
                    )
                    flagged.add(_normalize(food))
                    break
        can_use_groceries = groceries_from_day is not None and meal.day >= groceries_from_day
        for ingredient in meal.ingredients:
            staples = staples_in(ingredient)
            if staples is not None:
                missing = staples & set(out_of_staples)
                if not missing:
                    continue  # every kitchen has these
                # Out of it: it has to be on the grocery list, by its plain name.
                stocked = all(_is_stocked(name, grocery_stock) for name in missing)
            else:
                if _is_stocked(ingredient, stock_on(meal.day)):
                    continue
                stocked = _is_stocked(ingredient, grocery_stock)
            if not stocked and staples is None and _is_stocked(ingredient, pantry_stock):
                problems.append(
                    f'"{meal.title}" ({meal.when}) needs {ingredient}, which is past its '
                    "best-before date by then: cook it on an earlier day"
                )
            elif not stocked:
                problems.append(f'"{meal.title}" needs {ingredient}, which is not in the pantry')
            elif groceries_from_day is None:
                problems.append(
                    f'"{meal.title}" needs {ingredient} from the grocery list, but meals must use '
                    "only what's in the pantry"
                )
            elif not can_use_groceries and not (
                meal.recipe_id and _is_stocked(ingredient, topup_stock)
            ):
                problems.append(
                    f'"{meal.title}" ({meal.when}) needs {ingredient} from the grocery list, '
                    "before the shopping trip"
                )

    # The shopping list too: nobody should be told to buy peanut butter for a peanut allergy.
    for grocery in plan.extras:
        clash = first_clash([grocery], restrictions)
        if clash and _normalize(grocery) not in flagged:
            problems.append(f"the grocery list has {grocery}, which {clash_verb(clash)} {clash}")

    return problems
