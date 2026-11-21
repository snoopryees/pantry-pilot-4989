"""Recipe ideas from TheMealDB, used by the meal planner.

Docs: https://www.themealdb.com/api.php
The free test key "1" allows filtering by one main ingredient (filter.php?i=chicken_breast) and
looking up a recipe by id (lookup.php?i=52772). It's for development and education; a public
release needs a supporter key.

Successful calls are cached for the life of the server. A network problem returns no recipes, so
the planner still works offline, and isn't cached, so recipes come back once the network does.
"""

import random
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache

import httpx

from app.services import recipe_ranking
from app.services.foodtext import words

BASE_URL = "https://www.themealdb.com/api/json/v1/1"
TIMEOUT = 5
MAX_WORKERS = 8  # recipe lookups in flight at once
MAX_INGREDIENTS = 20  # TheMealDB stores strIngredient1 .. strIngredient20


@dataclass(frozen=True)
class Recipe:
    id: str
    title: str
    ingredients: tuple[str, ...]
    category: str = ""
    area: str = ""
    image: str = ""  # TheMealDB photo URL
    steps: tuple[str, ...] = ()  # the method, one step per item
    measures: tuple[str, ...] = ()  # each ingredient's measure as written ("200g"), same order

    @property
    def url(self) -> str:
        """The recipe's page on TheMealDB, with the full method and measures."""
        return f"https://www.themealdb.com/meal/{self.id}"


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


# The app's cuisine choices (web/src/data/preferences.js) as TheMealDB "areas". A cuisine not
# listed here is tried as one area of the same name; an area TheMealDB doesn't have finds nothing.
CUISINE_AREAS: dict[str, tuple[str, ...]] = {
    "mediterranean": ("Greek", "Spanish", "Moroccan", "Turkish"),
    "middle eastern": ("Egyptian", "Turkish"),
    "north american": ("American", "Canadian"),
}
MAX_AREAS = 6  # areas searched per plan, to keep the number of requests small


def areas_for(cuisines: list[str] | tuple[str, ...]) -> list[str]:
    """TheMealDB areas for the user's cuisines, in the user's order, without repeats.

    "thai" -> ["Thai"]; "north american" -> ["American", "Canadian"].
    """
    areas: list[str] = []
    for cuisine in cuisines:
        key = cuisine.strip().lower()
        for area in CUISINE_AREAS.get(key, (key.title(),)):
            if area not in areas:
                areas.append(area)
    return areas


@lru_cache(maxsize=32)
def recipe_ids_for_category(category: str) -> tuple[str, ...]:
    """Recipe ids from one TheMealDB category, such as Breakfast (it has only about 20)."""
    data = _get("filter.php", {"c": category})
    meals = (data or {}).get("meals") or []
    return tuple(meal["idMeal"] for meal in meals)


@lru_cache(maxsize=64)
def recipe_ids_for_area(area: str) -> tuple[str, ...]:
    """Recipe ids from one TheMealDB area (cuisine), such as Thai or Italian."""
    data = _get("filter.php", {"a": area})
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
    ingredients, measures = [], []
    for i in range(1, MAX_INGREDIENTS + 1):
        name = (meal.get(f"strIngredient{i}") or "").strip()
        if name:
            ingredients.append(name.lower())
            measures.append((meal.get(f"strMeasure{i}") or "").strip())
    return Recipe(
        id=meal["idMeal"],
        title=meal["strMeal"],
        ingredients=tuple(ingredients),
        category=meal.get("strCategory") or "",
        area=meal.get("strArea") or "",
        image=meal.get("strMealThumb") or "",
        steps=recipe_steps(meal.get("strInstructions") or ""),
        measures=tuple(measures),
    )


_STEP_LABEL = re.compile(r"^(step\s*\d+|\d+)[.):]?$", re.IGNORECASE)
_STEP_NUMBER = re.compile(r"^(step\s*)?\d+[.):]\s+", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def recipe_steps(instructions: str) -> tuple[str, ...]:
    """TheMealDB's free-text method as a list of steps.

    It comes as lines ("STEP 1", then the step), numbered lines, or one long paragraph. Labels
    and numbers are dropped (the app numbers the steps), and a lone paragraph is split into
    sentences.
    """
    lines = [line.strip() for line in instructions.splitlines()]
    steps = [_STEP_NUMBER.sub("", line) for line in lines if line and not _STEP_LABEL.match(line)]
    if len(steps) == 1:
        steps = _SENTENCE_END.split(steps[0])
    return tuple(step for step in steps if step)


def _fetch_recipes(recipe_ids: list[str]) -> list[Recipe]:
    """Fetch full recipes at the same time, keeping the order of `recipe_ids`.

    A recipe that can't be fetched is skipped; the others still come back.
    """

    def fetch(recipe_id: str) -> Recipe | None:
        try:
            return recipe(recipe_id)
        except FETCH_ERRORS:
            return None

    if not recipe_ids:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(recipe_ids))) as pool:
        return [rec for rec in pool.map(fetch, recipe_ids) if rec is not None]


def _pick(options: list[str] | tuple[str, ...], count: int) -> list[str]:
    """`count` of the options, chosen at random when there are more than that, else all of them
    in their order. TheMealDB lists recipes in a fixed order, so taking the first few would
    offer the same ones every time."""
    if len(options) <= count:
        return list(options)
    return random.sample(list(options), count)


def find_recipes(
    ranked_names: list[str],
    cuisines: list[str] | tuple[str, ...] = (),
    days_left: list[int | None] | None = None,
    items_to_search: int | None = None,
    per_item: int = 5,
    per_area: int = 3,
    categories: list[str] | tuple[str, ...] = (),
    per_category: int = 8,
    limit: int | None = 8,
) -> list[Recipe]:
    """Recipes for the soonest-expiring pantry items and from the user's favourite cuisines.

    Each recipe is scored (see recipe_ranking): food about to expire that it uses up counts most,
    a favourite cuisine adds a little, and ingredients you would have to buy count against it.
    `ranked_names` must already be sorted soonest-expiring first, and `days_left` (same order)
    says how soon each expires; without it every item counts the same. Every item expiring within
    two days is searched (see recipe_ranking.items_to_search), or the 5 soonest if fewer, up to
    10; `items_to_search` overrides that. Only a few areas are searched, to keep the number of
    requests small. When TheMealDB has more recipes for an
    item or area than we take, a random few are taken, so asking again gives different
    suggestions instead of always the first ones in its list. `limit=None` returns everything
    found. `categories` are TheMealDB categories searched as well (Breakfast, when breakfasts
    are planned: searching by ingredient almost never finds one). Allergies and diets are not
    checked here: see graph.suitable_recipes.
    """
    found: dict[str, Recipe] = {}
    liked_areas = areas_for(cuisines)
    wanted: list[str] = []  # recipe ids to fetch, pantry items first
    try:
        # The id lookups stay one after another, so a network that's down fails once, not once
        # per item. The full-recipe lookups (the bulk of the requests) then run together.
        count = items_to_search or recipe_ranking.items_to_search(days_left)
        for name in ranked_names[:count]:
            for query in ingredient_queries(name):
                ids = recipe_ids_for(query)
                if ids:
                    wanted.extend(_pick(ids, per_item))
                    break  # the most specific query that worked is enough
        for area in _pick(liked_areas, MAX_AREAS):
            wanted.extend(_pick(recipe_ids_for_area(area), per_area))
        for category in categories:
            wanted.extend(_pick(recipe_ids_for_category(category), per_category))
    except FETCH_ERRORS:
        pass  # TheMealDB is unreachable: plan with the recipes found so far, maybe none

    for rec in _fetch_recipes(list(dict.fromkeys(wanted))):
        found[rec.id] = rec

    foods = recipe_ranking.pantry_foods(ranked_names, days_left)
    liked = {area.lower() for area in liked_areas}
    scores = {
        rec.id: recipe_ranking.score_recipe(
            rec.ingredients, rec.area, foods, liked, recipe_ranking.JITTER
        )
        for rec in found.values()
    }
    return sorted(found.values(), key=lambda rec: scores[rec.id], reverse=True)[:limit]
