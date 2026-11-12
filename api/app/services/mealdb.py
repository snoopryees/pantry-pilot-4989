"""Recipe ideas from TheMealDB, used by the meal planner.

Docs: https://www.themealdb.com/api.php
The free test key "1" allows filtering by one main ingredient (filter.php?i=chicken_breast) and
looking up a recipe by id (lookup.php?i=52772). It's for development and education; a public
release needs a supporter key.

Successful calls are cached for the life of the server. A network problem returns no recipes, so
the planner still works offline, and isn't cached, so recipes come back once the network does.
"""

from dataclasses import dataclass
from functools import lru_cache

import httpx

from app.services.foodtext import words

BASE_URL = "https://www.themealdb.com/api/json/v1/1"
TIMEOUT = 5
MAX_INGREDIENTS = 20  # TheMealDB stores strIngredient1 .. strIngredient20


@dataclass(frozen=True)
class Recipe:
    id: str
    title: str
    ingredients: tuple[str, ...]
    category: str = ""
    area: str = ""


# What a failed TheMealDB call raises (ValueError covers a reply that isn't JSON).
FETCH_ERRORS = (httpx.HTTPError, ValueError)


def _get(path: str, params: dict) -> dict:
    """GET one TheMealDB endpoint. Raises one of FETCH_ERRORS on a network or HTTP error.

    Raising, rather than returning None, keeps the @lru_cache functions below from remembering a
    failure: lru_cache only caches values that are returned.
    """
    res = httpx.get(f"{BASE_URL}/{path}", params=params, timeout=TIMEOUT)
    res.raise_for_status()
    return res.json()


def ingredient_queries(pantry_name: str) -> list[str]:
    """Ways to ask TheMealDB for a pantry item, most specific first.

    "Chicken thighs" -> ["chicken_thighs", "chicken_thigh", "chicken"]
    "Milk 2%, 4 L"   -> ["milk"]
    """
    main = pantry_name.split(",")[0].lower()
    raw = [w for w in main.replace("%", " ").split() if w.isalpha()]
    single = words(main)
    candidates = ["_".join(raw), "_".join(single), *single[:1]]
    return list(dict.fromkeys(c for c in candidates if c))  # dedupe, keep order


@lru_cache(maxsize=256)
def recipe_ids_for(ingredient: str) -> tuple[str, ...]:
    """Recipe ids whose main ingredient is `ingredient`, spelled like chicken_breast."""
    data = _get("filter.php", {"i": ingredient})
    meals = (data or {}).get("meals") or []
    return tuple(meal["idMeal"] for meal in meals)


@lru_cache(maxsize=512)
def recipe(recipe_id: str) -> Recipe | None:
    """Full recipe by id, or None if it can't be fetched."""
    data = _get("lookup.php", {"i": recipe_id})
    meals = (data or {}).get("meals") or []
    if not meals:
        return None
    meal = meals[0]
    ingredients = []
    for i in range(1, MAX_INGREDIENTS + 1):
        name = (meal.get(f"strIngredient{i}") or "").strip()
        if name:
            ingredients.append(name.lower())
    return Recipe(
        id=meal["idMeal"],
        title=meal["strMeal"],
        ingredients=tuple(ingredients),
        category=meal.get("strCategory") or "",
        area=meal.get("strArea") or "",
    )


def _pantry_overlap(rec: Recipe, pantry_words: list[set[str]]) -> int:
    """How many pantry items this recipe uses, by shared words ("chicken thighs" ~ "chicken")."""
    recipe_words = [set(words(ingredient)) for ingredient in rec.ingredients]
    return sum(1 for item in pantry_words if any(item & r for r in recipe_words))


def find_recipes(
    ranked_names: list[str], items_to_search: int = 5, per_item: int = 3, limit: int = 8
) -> list[Recipe]:
    """Recipes for the soonest-expiring pantry items, best pantry match first.

    `ranked_names` must already be sorted soonest-expiring first. Only the first few items are
    searched, to keep the number of requests small.
    """
    found: dict[str, Recipe] = {}
    try:
        for name in ranked_names[:items_to_search]:
            for query in ingredient_queries(name):
                ids = recipe_ids_for(query)
                if ids:
                    for recipe_id in ids[:per_item]:
                        rec = recipe(recipe_id)
                        if rec is not None:
                            found[rec.id] = rec
                    break  # the most specific query that worked is enough
    except FETCH_ERRORS:
        pass  # TheMealDB is unreachable: plan with the recipes found so far, maybe none

    pantry_words = [set(words(name)) for name in ranked_names]
    ranked = sorted(found.values(), key=lambda r: _pantry_overlap(r, pantry_words), reverse=True)
    return ranked[:limit]
