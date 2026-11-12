"""TheMealDB service tests. _get is replaced with canned responses, so no network is used."""

import httpx
import pytest

from app.services import mealdb

FILTER = {
    "spinach": {"meals": [{"idMeal": "1", "strMeal": "Spinach pie"}]},
    "chicken": {"meals": [{"idMeal": "2", "strMeal": "Chicken stir-fry"}]},
}
LOOKUP = {
    "1": {
        "meals": [
            {
                "idMeal": "1",
                "strMeal": "Spinach pie",
                "strCategory": "Vegetarian",
                "strArea": "Greek",
                "strIngredient1": "Spinach",
                "strIngredient2": "Feta",
                "strIngredient3": "",
                "strIngredient4": None,
            }
        ]
    },
    "2": {
        "meals": [
            {
                "idMeal": "2",
                "strMeal": "Chicken stir-fry",
                "strIngredient1": "Chicken Thighs",
                "strIngredient2": "Spinach",
                "strIngredient3": "Soy Sauce",
            }
        ]
    },
}


@pytest.fixture
def requests(monkeypatch) -> list[tuple[str, dict]]:
    """Answer TheMealDB calls from FILTER and LOOKUP, and record every request made."""
    made: list[tuple[str, dict]] = []

    def fake_get(path, params):
        made.append((path, params))
        if path == "filter.php":
            return FILTER.get(params["i"], {"meals": None})
        if path == "lookup.php":
            return LOOKUP.get(params["i"], {"meals": None})
        return None

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe_ids_for.cache_clear()
    mealdb.recipe.cache_clear()
    yield made
    mealdb.recipe_ids_for.cache_clear()
    mealdb.recipe.cache_clear()


@pytest.mark.parametrize(
    ("name", "queries"),
    [
        ("Chicken thighs", ["chicken_thighs", "chicken_thigh", "chicken"]),
        ("Spinach, bagged", ["spinach"]),
        ("Milk 2%, 4 L", ["milk"]),
        ("Greek yogurt", ["greek_yogurt", "greek"]),
    ],
)
def test_ingredient_queries(name, queries):
    assert mealdb.ingredient_queries(name) == queries


def test_recipe_reads_ingredients_and_skips_blanks(requests):
    rec = mealdb.recipe("1")

    assert rec.title == "Spinach pie"
    assert rec.ingredients == ("spinach", "feta")
    assert rec.area == "Greek"


def test_unknown_recipe_is_none(requests):
    assert mealdb.recipe("999") is None


def test_find_recipes_falls_back_to_a_shorter_query(requests):
    recipes = mealdb.find_recipes(["Chicken thighs"])

    assert [r.title for r in recipes] == ["Chicken stir-fry"]
    tried = [p["i"] for path, p in requests if path == "filter.php"]
    assert tried == ["chicken_thighs", "chicken_thigh", "chicken"]


def test_find_recipes_ranks_by_pantry_overlap(requests):
    recipes = mealdb.find_recipes(["Spinach, bagged", "Chicken thighs"])

    # The stir-fry uses both pantry items, the pie only one.
    assert [r.title for r in recipes] == ["Chicken stir-fry", "Spinach pie"]


def test_results_are_cached(requests):
    mealdb.find_recipes(["Spinach, bagged"])
    count = len(requests)
    mealdb.find_recipes(["Spinach, bagged"])

    assert len(requests) == count


def offline(path, params):
    raise httpx.ConnectError("No connection could be made")


def test_network_failure_means_no_recipes(requests, monkeypatch):
    monkeypatch.setattr(mealdb, "_get", offline)

    assert mealdb.find_recipes(["Spinach, bagged"]) == []


def test_network_failure_is_not_cached(requests, monkeypatch):
    real_get = mealdb._get
    monkeypatch.setattr(mealdb, "_get", offline)
    assert mealdb.find_recipes(["Spinach, bagged"]) == []

    monkeypatch.setattr(mealdb, "_get", real_get)  # the network is back

    assert [r.title for r in mealdb.find_recipes(["Spinach, bagged"])] == ["Spinach pie"]


def test_stops_searching_once_the_network_is_down(requests, monkeypatch):
    calls = []

    def count_and_fail(path, params):
        calls.append(path)
        raise httpx.ConnectTimeout("timed out")

    monkeypatch.setattr(mealdb, "_get", count_and_fail)

    mealdb.find_recipes(["Spinach, bagged", "Chicken thighs", "Milk"])

    assert len(calls) == 1  # not one slow timeout per pantry item
