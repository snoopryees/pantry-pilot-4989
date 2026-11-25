"""Ranking recipes for the meal planner: one score instead of a strict order of rules.

The old ranking sorted by (uses any pantry food, favourite cuisine, number of pantry items), so a
recipe using only the olive oil tied with one using spinach that expires tomorrow, a favourite
cuisine beat a recipe that used up more food, and long recipes won by having more ingredients to
match. This scores each recipe with weights instead:

    score = urgency of the pantry food it uses up
          + a small bonus for a favourite cuisine
          - a penalty for the share of its ingredients you would have to buy
          + a little random jitter, so equal recipes don't always come out in the same order

Using up food that is about to spoil is the point of the app, so it carries the most weight.
"""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.agents.critic_rules import staples_in
from app.services.foodtext import FoodName, food_name, same_food

# What a pantry food is worth when a recipe uses it, by days until its best-before date. The
# 2-day and 4-day lines are the same as the urgent and soon chips in web/src/lib/expiry.js.
URGENT_DAYS = 2
SOON_DAYS = 4
URGENT_WEIGHT = 3.0
SOON_WEIGHT = 2.0
FRESH_WEIGHT = 1.0
NO_DATE_WEIGHT = 0.5  # no best-before date: it may still be worth using, but nothing is pressing

CUISINE_BONUS = 1.0  # a hint: less than one item that is about to expire
MISSING_PENALTY = 2.0  # times the share of the recipe's ingredients that aren't in the pantry
JITTER = 0.25  # up to this much is added at random, so near-equal recipes vary between plans

MAX_PER_CATEGORY = 4  # recipes from one TheMealDB category (Chicken, Beef...) in the final list

# Which pantry items get a recipe search. Everything that expires within URGENT_DAYS gets one, so
# no urgent food is left without recipe ideas, but never fewer than MIN_SEARCH_ITEMS (the soonest
# ones) and never more than MAX_SEARCH_ITEMS, to keep the number of requests down.
MIN_SEARCH_ITEMS = 5
MAX_SEARCH_ITEMS = 10


def items_to_search(days_left: Sequence[int | None] | None) -> int:
    """How many of the pantry items (soonest-expiring first) to search recipes for.

    The urgent ones (best-before today up to URGENT_DAYS from now) all count, topped up to
    MIN_SEARCH_ITEMS with the next soonest, and capped at MAX_SEARCH_ITEMS. Without dates it is
    MIN_SEARCH_ITEMS. Food already past its date is left out of the pantry before this is called.
    """
    if days_left is None:
        return MIN_SEARCH_ITEMS
    urgent = sum(1 for days in days_left if days is not None and days <= URGENT_DAYS)
    return min(max(urgent, MIN_SEARCH_ITEMS), MAX_SEARCH_ITEMS)


def urgency_weight(days_left: int | None) -> float:
    if days_left is None:
        return NO_DATE_WEIGHT
    if days_left <= URGENT_DAYS:
        return URGENT_WEIGHT
    if days_left <= SOON_DAYS:
        return SOON_WEIGHT
    return FRESH_WEIGHT


@dataclass(frozen=True)
class PantryFood:
    """A pantry item as the ranking sees it: its name and what using it up is worth."""

    name: FoodName
    weight: float

    @property
    def words(self) -> frozenset[str]:
        return self.name.words


def pantry_foods(names: Sequence[str], days_left: Sequence[int | None] | None) -> list[PantryFood]:
    """The pantry for ranking. Without `days_left` every item is worth the same."""
    foods = []
    for i, name in enumerate(names):
        weight = FRESH_WEIGHT if days_left is None else urgency_weight(days_left[i])
        foods.append(PantryFood(food_name(name), weight))
    return foods


def _covers(food: FoodName, ingredient: FoodName) -> bool:
    """Whether a pantry item and a recipe ingredient are the same food, either way round
    (foodtext.same_food). "Chicken thighs" covers "chicken", but not "chicken stock", and potato
    chips don't cover potatoes."""
    return same_food(food, ingredient)


def score_recipe(
    ingredients: Sequence[str],
    area: str,
    foods: Sequence[PantryFood],
    liked_areas: set[str],
    jitter: float = JITTER,
) -> float:
    """How good a match this recipe is for the pantry. Higher is better."""
    needed = [
        food_name(ingredient)
        for ingredient in ingredients
        if staples_in(ingredient) is None  # salt, pepper, sugar and water never need buying
    ]
    used = sum(
        food.weight
        for food in foods
        if any(_covers(food.name, ingredient) for ingredient in needed)
    )
    missing = [
        ingredient
        for ingredient in needed
        if not any(_covers(food.name, ingredient) for food in foods)
    ]
    missing_share = len(missing) / len(needed) if needed else 0.0
    bonus = CUISINE_BONUS if area.lower() in liked_areas else 0.0
    return used + bonus - MISSING_PENALTY * missing_share + random.uniform(0, jitter)


def diversify(
    recipes: Sequence, limit: int, category_of: Callable, per_category: int = MAX_PER_CATEGORY
) -> list:
    """The first `limit` recipes, taking at most `per_category` from one category (a recipe with
    no category isn't limited). If that leaves the list short, the skipped ones fill it, in order.
    """
    picked: list = []
    skipped: list = []
    counts: dict[str, int] = {}
    for rec in recipes:
        category = category_of(rec)
        if category and counts.get(category, 0) >= per_category:
            skipped.append(rec)
            continue
        if category:
            counts[category] = counts.get(category, 0) + 1
        picked.append(rec)
    return [*picked, *skipped][:limit] if len(picked) < limit else picked[:limit]


def _uses(ingredients: Sequence[str], food: PantryFood) -> bool:
    return any(_covers(food.name, food_name(ingredient)) for ingredient in ingredients)


def cover_urgent(recipes: Sequence, limit: int, foods: Sequence[PantryFood]) -> list:
    """Reorder best-first `recipes` so the first `limit` of them include a recipe for each
    urgent pantry food (weight URGENT_WEIGHT) that any recipe uses.

    The score already favours recipes that use urgent food, but with many urgent items one can
    still miss the cut. For each urgent food with no recipe in the first `limit`, the best recipe
    that uses it takes the place of the lowest-ranked one that uses no urgent food. Recipes need
    `.ingredients`.
    """
    urgent = [food for food in foods if food.weight == URGENT_WEIGHT and food.words]
    top, rest = list(recipes[:limit]), list(recipes[limit:])
    for food in urgent:
        if any(_uses(rec.ingredients, food) for rec in top):
            continue
        candidate = next((rec for rec in rest if _uses(rec.ingredients, food)), None)
        if candidate is None:
            continue  # no recipe uses it; the LLM can plan something with it by itself
        victim = next(
            (
                rec
                for rec in reversed(top)
                if not any(_uses(rec.ingredients, other) for other in urgent)
            ),
            None,
        )
        if victim is None:
            break  # every recipe already uses urgent food
        top.remove(victim)
        rest.remove(candidate)
        top.append(candidate)
    return [*top, *rest]
