"""TheMealDB service tests. _get is replaced with canned responses, so no network is used."""

import httpx
import pytest

from app.services import mealdb, recipe_ranking


@pytest.fixture(autouse=True)
def no_jitter(monkeypatch):
    """Scores get a little random jitter in real use; tests want the plain order."""
    monkeypatch.setattr(recipe_ranking, "JITTER", 0)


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
                "strMealThumb": "https://www.themealdb.com/images/media/meals/pie.jpg",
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
    assert rec.image == "https://www.themealdb.com/images/media/meals/pie.jpg"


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


THAI_LIST = {"meals": [{"idMeal": "3", "strMeal": "Pad see ew"}]}
LOOKUP_THAI = {
    "meals": [
        {
            "idMeal": "3",
            "strMeal": "Pad see ew",
            "strArea": "Thai",
            "strIngredient1": "Rice noodles",
            "strIngredient2": "Soy Sauce",
        }
    ]
}


@pytest.fixture
def with_thai(monkeypatch, requests):
    """Add a Thai area list and one Thai recipe to the canned TheMealDB answers."""
    original = mealdb._get

    def fake_get(path, params):
        if path == "filter.php" and params.get("a") == "Thai":
            requests.append((path, params))
            return THAI_LIST
        if path == "lookup.php" and params["i"] == "3":
            requests.append((path, params))
            return LOOKUP_THAI
        return original(path, params)

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe_ids_for_area.cache_clear()
    yield requests
    mealdb.recipe_ids_for_area.cache_clear()


@pytest.mark.parametrize(
    ("cuisines", "areas"),
    [
        (["thai"], ["Thai"]),
        (["north american"], ["American", "Canadian"]),
        (
            ["mediterranean", "middle eastern"],
            ["Greek", "Spanish", "Moroccan", "Turkish", "Egyptian"],
        ),
        (["Italian", "italian"], ["Italian"]),
    ],
)
def test_areas_for_maps_app_cuisines_to_themealdb_areas(cuisines, areas):
    assert mealdb.areas_for(cuisines) == areas


def test_favourite_cuisines_are_searched_but_using_up_food_comes_first(with_thai):
    # Pad see ew is Thai, a favourite, but uses nothing in the pantry, so it comes last.
    recipes = mealdb.find_recipes(["Spinach, bagged", "Chicken thighs"], cuisines=["thai"])

    assert [r.title for r in recipes] == ["Chicken stir-fry", "Spinach pie", "Pad see ew"]
    assert ("filter.php", {"a": "Thai"}) in with_thai


def test_using_up_more_food_beats_a_favourite_cuisine(with_thai):
    # Pad see ew uses the rice noodles (1 item), the stir-fry uses 2. Thai is a favourite, but it
    # only adds a little, so using up more food still wins.
    recipes = mealdb.find_recipes(
        ["Rice noodles", "Spinach, bagged", "Chicken thighs"], cuisines=["thai"]
    )

    assert [r.title for r in recipes] == ["Chicken stir-fry", "Pad see ew", "Spinach pie"]


def test_limit_none_returns_everything_found(with_thai):
    recipes = mealdb.find_recipes(["Spinach, bagged", "Chicken thighs"], ["thai"], limit=None)

    assert len(recipes) == 3


def test_without_cuisines_no_area_is_searched(with_thai):
    mealdb.find_recipes(["Spinach, bagged"])

    assert not [p for path, p in with_thai if path == "filter.php" and "a" in p]


def test_only_a_few_areas_are_searched(monkeypatch, requests):
    areas: list[str] = []

    def fake_get(path, params):
        if "a" in params:
            areas.append(params["a"])
        return {"meals": None}

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe_ids_for_area.cache_clear()

    mealdb.find_recipes([], cuisines=["mediterranean", "thai", "indian", "french", "italian"])

    # Eight areas are liked, but only MAX_AREAS are searched, chosen at random.
    assert len(areas) == len(set(areas)) == mealdb.MAX_AREAS
    assert set(areas) <= {
        "Greek",
        "Spanish",
        "Moroccan",
        "Turkish",
        "Thai",
        "Indian",
        "French",
        "Italian",
    }


def test_more_recipes_than_we_take_are_chosen_at_random(monkeypatch):
    ids = [str(n) for n in range(1, 21)]

    taken = {tuple(mealdb._pick(ids, 5)) for _ in range(30)}

    assert all(len(group) == 5 and len(set(group)) == 5 for group in taken)
    assert len(taken) > 1  # not always the first five


def test_fewer_recipes_than_we_take_are_all_kept_in_order():
    assert mealdb._pick(["a", "b", "c"], 5) == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("instructions", "steps"),
    [
        (
            "STEP 1\r\nHeat the oil.\r\n\r\nSTEP 2\r\nAdd the onions.",
            ("Heat the oil.", "Add the onions."),
        ),
        ("1. Heat the oil.\n2. Add the onions.", ("Heat the oil.", "Add the onions.")),
        (
            "Heat the oil. Add the onions. Serve hot.",
            ("Heat the oil.", "Add the onions.", "Serve hot."),
        ),
        ("", ()),
    ],
)
def test_recipe_steps_from_themealdb_text(instructions, steps):
    assert mealdb.recipe_steps(instructions) == steps


def test_recipe_has_its_steps_and_page(monkeypatch, requests):
    original = mealdb._get

    def with_method(path, params):
        data = original(path, params)
        if path == "lookup.php" and data.get("meals"):
            data = {"meals": [{**data["meals"][0], "strInstructions": "Mix.\r\nBake."}]}
        return data

    monkeypatch.setattr(mealdb, "_get", with_method)

    rec = mealdb.recipe("1")

    assert rec.steps == ("Mix.", "Bake.")
    assert rec.url == "https://www.themealdb.com/meal/1"


def test_every_urgent_item_is_searched_not_only_the_five_soonest(monkeypatch, requests):
    searched: list[str] = []

    def fake_get(path, params):
        if path == "filter.php" and "i" in params:
            searched.append(params["i"])
        return {"meals": None}

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe_ids_for.cache_clear()
    names = ["Apple", "Banana", "Carrot", "Dates", "Eggs", "Figs", "Grapes", "Honey"]

    mealdb.find_recipes(names, days_left=[0, 0, 1, 1, 2, 2, 2, 30])
    urgent_only = {q for q in searched if q in {n.lower() for n in names[:7]}}

    assert len(urgent_only) == 7  # all seven urgent foods, not just five
    assert "honey" not in searched  # fresh food past the urgent ones isn't searched


def test_five_are_searched_when_fewer_are_urgent(monkeypatch, requests):
    searched: list[str] = []

    def fake_get(path, params):
        if path == "filter.php" and "i" in params:
            searched.append(params["i"])
        return {"meals": None}

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe_ids_for.cache_clear()
    names = ["Apple", "Banana", "Carrot", "Dates", "Eggs", "Figs", "Grapes"]

    mealdb.find_recipes(names, days_left=[1, 10, 11, 12, 13, 14, 15])

    assert {"apple", "banana", "carrot", "date", "egg"} <= set(searched)
    assert "fig" not in searched and "grape" not in searched


def test_categories_are_searched_too(monkeypatch, requests):
    asked: list[dict] = []

    def fake_get(path, params):
        asked.append(params)
        if path == "filter.php" and params.get("c") == "Breakfast":
            return {"meals": [{"idMeal": "1"}]}
        if path == "lookup.php":
            return LOOKUP.get(params["i"], {"meals": None})
        return {"meals": None}

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe_ids_for_category.cache_clear()

    recipes = mealdb.find_recipes([], categories=["Breakfast"])

    assert {"c": "Breakfast"} in asked
    assert [r.id for r in recipes] == ["1"]
    mealdb.recipe_ids_for_category.cache_clear()
