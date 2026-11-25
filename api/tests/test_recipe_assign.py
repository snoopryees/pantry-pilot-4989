"""Giving recipes to meal slots in code: which recipe fits which slot, and the limits."""

from app.services.mealdb import Recipe
from app.services.recipe_assign import assign_recipes, fits_meal, missing_items, spare_recipes

PANTRY = ["Spinach, bagged", "Chicken thighs", "Eggs", "Rice"]


def recipe(id: str, *ingredients: str, category: str = "Chicken") -> Recipe:
    return Recipe(id=id, title=f"Dish {id}", ingredients=ingredients, category=category)


def dinners(days: int) -> list[tuple[int, str]]:
    return [(day, "dinner") for day in range(days)]


def test_breakfast_slots_take_only_breakfast_recipes():
    assert fits_meal(recipe("1", "eggs", category="Breakfast"), "breakfast")
    assert not fits_meal(recipe("2", "chicken thighs", category="Chicken"), "breakfast")


def test_lunch_takes_soups_and_salads_from_sides_and_starters():
    # TheMealDB files soups under Side and Starter, so lunch takes those.
    for category in ("Chicken", "Vegetarian", "Pasta", "Side", "Starter", ""):
        assert fits_meal(recipe("1", "x", category=category), "lunch")
    for category in ("Dessert", "Breakfast"):
        assert not fits_meal(recipe("1", "x", category=category), "lunch")


def test_dinner_takes_main_dishes_only():
    for category in ("Chicken", "Vegetarian", "Pasta", ""):
        assert fits_meal(recipe("1", "x", category=category), "dinner")
    # Sides and starters also hold breads and nibbles, which aren't a dinner.
    for category in ("Dessert", "Breakfast", "Side", "Starter"):
        assert not fits_meal(recipe("1", "x", category=category), "dinner")


def test_missing_items_leave_out_staples_and_what_the_pantry_has():
    soup = recipe("1", "spinach", "salt", "black pepper", "onion", "chicken stock")

    assert missing_items(soup, PANTRY) == ["onion", "chicken stock"]


def test_a_staple_the_household_ran_out_of_counts_as_missing():
    assert missing_items(recipe("1", "rice", "salt"), PANTRY, ["salt"]) == ["salt"]


def test_every_slot_a_recipe_fits_gets_one_best_first():
    recipes = [recipe("a", "spinach"), recipe("b", "chicken thighs"), recipe("c", "eggs")]

    assigned = assign_recipes(dinners(2), recipes, PANTRY, groceries_from_day=0)

    assert {slot: r.id for slot, r in assigned.items()} == {(0, "dinner"): "a", (1, "dinner"): "b"}


def test_each_recipe_is_used_once_and_leftover_slots_go_to_the_llm():
    assigned = assign_recipes(dinners(3), [recipe("a", "rice")], PANTRY, groceries_from_day=0)

    assert list(assigned) == [(0, "dinner")]


def test_before_the_trip_a_recipe_may_need_a_small_top_up():
    needs_two = recipe("a", "spinach", "onion", "lemon")
    needs_three = recipe("b", "rice", "leeks", "cream", "bacon")

    assigned = assign_recipes(dinners(3), [needs_three, needs_two], PANTRY, groceries_from_day=2)

    # Days 0 and 1 are before the trip: two missing items is a top-up, three waits for day 2.
    assert {slot: r.id for slot, r in assigned.items()} == {(0, "dinner"): "a", (2, "dinner"): "b"}


def test_the_top_up_limit_can_be_set_to_nothing():
    needs_onion = recipe("a", "spinach", "onion")
    covered = recipe("b", "rice", "eggs")

    assigned = assign_recipes(
        dinners(3), [needs_onion, covered], PANTRY, groceries_from_day=2, max_topup=0
    )

    assert {slot: r.id for slot, r in assigned.items()} == {(0, "dinner"): "b", (2, "dinner"): "a"}


def test_with_groceries_off_only_recipes_the_pantry_covers():
    needs_onion = recipe("a", "spinach", "onion")

    assert assign_recipes(dinners(3), [needs_onion], PANTRY, groceries_from_day=None) == {}


def test_a_recipe_missing_too_much_is_skipped():
    long_list = recipe("a", "spinach", "b1", "b2", "b3", "b4")

    assert assign_recipes(dinners(1), [long_list], PANTRY, 0, max_missing=3) == {}
    assert assign_recipes(dinners(1), [long_list], PANTRY, 0, max_missing=4) != {}


def test_the_whole_shopping_list_stays_within_the_limit():
    first = recipe("a", "spinach", "x1", "x2", "x3")
    second = recipe("b", "rice", "y1", "y2", "y3")
    shares = recipe("c", "eggs", "x1", "x2")

    assigned = assign_recipes(dinners(3), [first, second, shares], PANTRY, 0, max_groceries=5)

    # The second recipe would take the list to 6 items; the third adds nothing new.
    assert [r.id for r in assigned.values()] == ["a", "c"]


# --- Alternatives for a skipped meal ---


def test_each_slot_with_a_recipe_gets_up_to_two_others():
    recipes = [recipe(x, "rice") for x in "abcdef"]
    assigned = assign_recipes(dinners(2), recipes, PANTRY, 0)

    spares = spare_recipes(dinners(2), recipes, assigned, PANTRY, 0)

    assert {slot: [r.id for r in rs] for slot, rs in spares.items()} == {
        (0, "dinner"): ["c", "d"],
        (1, "dinner"): ["e", "f"],
    }


def test_spares_are_never_a_planned_recipe_or_repeated():
    recipes = [recipe(x, "rice") for x in "abc"]
    assigned = assign_recipes(dinners(2), recipes, PANTRY, 0)

    spares = spare_recipes(dinners(2), recipes, assigned, PANTRY, 0)

    offered = [r.id for rs in spares.values() for r in rs]
    assert offered == ["c"]


def test_spares_follow_the_meal_type_and_the_shopping_trip():
    planned = recipe("a", "rice")
    needs_three = recipe("b", "rice", "onion", "leeks", "cream")
    pancakes = recipe("c", "eggs", category="Breakfast")
    assigned = {(0, "dinner"): planned}

    spares = spare_recipes(dinners(1), [planned, needs_three, pancakes], assigned, PANTRY, 2)

    # Tonight is before the trip (day 2) and three missing items is more than a top-up;
    # pancakes aren't a dinner.
    assert spares == {}


def test_a_recipe_that_uses_no_pantry_food_is_left_for_the_llm():
    # Second run-through: a favourite-cuisine Fettuccine Alfredo used nothing in the pantry.
    alfredo = recipe("a", "fettuccine", "heavy cream", "parmesan", category="Pasta")
    rice = recipe("b", "rice", "soy sauce")

    assert assign_recipes(dinners(2), [alfredo, rice], PANTRY, 0) == {(0, "dinner"): rice}


def test_a_spare_uses_some_pantry_food():
    # From the demo run-through: a skipped meal was swapped for a pasta salad that used nothing.
    planned = recipe("a", "rice")
    nothing = recipe("b", "farfalle", "salt", "tuna", category="Pasta")
    spinach = recipe("c", "spinach", "salt", "farfalle", category="Pasta")
    assigned = {(0, "dinner"): planned}

    spares = spare_recipes(dinners(1), [planned, nothing, spinach], assigned, PANTRY, 0)

    assert [r.id for r in spares[(0, "dinner")]] == ["c"]


def test_slots_the_llm_plans_get_no_spares():
    recipes = [recipe("a", "rice"), recipe("b", "rice")]

    assert spare_recipes(dinners(1), recipes, {}, PANTRY, 0) == {}
