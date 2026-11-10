"""The critic's checks, in plain Python so the LLM can't talk its way past them.

Ingredient matching is strict on purpose: "chicken breast" is not covered by "Chicken thighs".
Allergen matching looks for known ingredient words. A restriction not in ALLERGENS is matched as a
literal word, so it only catches ingredients named that way.
"""

import re

from app.models import MealPlan

_WORD = re.compile(r"[^\W\d_]+")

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
    "cream",
    "ghee",
    "milk",
    "mozzarella",
    "parmesan",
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


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("oes"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _normalize(text: str) -> str:
    return " ".join(_singular(word) for word in _WORD.findall(text.lower()))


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
}
_NOT_DAIRY_NORMALIZED = tuple(_normalize(name) for name in _NOT_DAIRY)
_DAIRY_KEYS = {"dairy", "milk", "lactose"}


def _contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


def _has_allergen(ingredient: str, restriction: str) -> bool:
    text = _normalize(ingredient)
    key = _normalize(restriction)
    if key in _DAIRY_KEYS:
        for name in _NOT_DAIRY_NORMALIZED:
            text = f" {text} ".replace(f" {name} ", " ").strip()
    return any(_contains(text, word) for word in ALLERGENS.get(key, {key}))


def _is_stocked(ingredient: str, stock: list[set[str]]) -> bool:
    needed = set(_normalize(ingredient).split())
    return bool(needed) and any(needed <= available for available in stock)


def check_plan(plan: MealPlan, pantry_names: list[str], restrictions: list[str]) -> list[str]:
    """Return every problem with the plan. An empty list means it passed."""
    stock = [set(_normalize(name).split()) for name in [*pantry_names, *plan.extras]]
    problems: list[str] = []

    for meal in plan.meals:
        if not meal.ingredients:
            problems.append(f'"{meal.title}" lists no ingredients to check')
        for restriction in restrictions:
            for food in [meal.title, *meal.ingredients]:
                if _has_allergen(food, restriction):
                    problems.append(f'"{meal.title}" contains {restriction}: {food}')
                    break
        for ingredient in meal.ingredients:
            if not _is_stocked(ingredient, stock):
                problems.append(f'"{meal.title}" needs {ingredient}, which is not in the pantry')

    return problems
