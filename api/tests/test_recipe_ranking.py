"""The recipe score: what it rewards, what it penalises, and the category limit."""

from app.services import recipe_ranking as rr
from app.services.mealdb import Recipe


def foods(*pairs: tuple[str, int | None]) -> list[rr.PantryFood]:
    return rr.pantry_foods([name for name, _ in pairs], [days for _, days in pairs])


def score(ingredients, pantry, area="", liked=()):
    return rr.score_recipe(ingredients, area, pantry, set(liked), jitter=0)


def test_food_about_to_expire_is_worth_more():
    pantry = foods(("Spinach", 1), ("Rice", 30))

    assert score(["spinach"], pantry) > score(["rice"], pantry)


def test_weights_follow_the_chip_thresholds():
    assert rr.urgency_weight(0) == rr.urgency_weight(2) == rr.URGENT_WEIGHT
    assert rr.urgency_weight(3) == rr.urgency_weight(4) == rr.SOON_WEIGHT
    assert rr.urgency_weight(5) == rr.FRESH_WEIGHT
    assert rr.urgency_weight(None) == rr.NO_DATE_WEIGHT


def test_using_two_items_beats_one_when_they_expire_alike():
    pantry = foods(("Spinach", 3), ("Eggs", 3))

    assert score(["spinach", "eggs"], pantry) > score(["spinach", "flour"], pantry)


def test_a_favourite_cuisine_helps_but_does_not_beat_expiring_food():
    pantry = foods(("Spinach", 1))
    expiring = score(["spinach"], pantry, area="Greek")
    liked_only = score(["noodles"], pantry, area="Thai", liked=["thai"])

    assert expiring > liked_only


def test_a_favourite_cuisine_breaks_a_tie():
    pantry = foods(("Spinach", 5))

    assert score(["spinach"], pantry, "Thai", ["thai"]) > score(
        ["spinach"], pantry, "Greek", ["thai"]
    )


def test_ingredients_you_would_have_to_buy_count_against_a_recipe():
    pantry = foods(("Spinach", 5))
    short = score(["spinach", "feta"], pantry)
    long = score(["spinach", "feta", "olives", "pastry", "lemon"], pantry)

    assert short > long


def test_staples_are_not_counted_as_missing():
    pantry = foods(("Spinach", 5))

    assert score(["spinach", "salt", "black pepper", "water"], pantry) == score(["spinach"], pantry)


def test_a_longer_ingredient_list_does_not_win_by_matching_more_words():
    pantry = foods(("Spinach", 5))
    plain = score(["spinach"], pantry)
    long = score(["spinach", "spinach leaves", "baby spinach", "spinach stock"], pantry)

    assert plain >= long


def test_a_name_that_only_shares_a_word_is_a_different_food():
    pantry = foods(("Chicken thighs", 1))

    assert score(["chicken"], pantry) > score(["chicken stock"], pantry)


def test_without_days_every_item_counts_the_same():
    pantry = rr.pantry_foods(["Spinach", "Rice"], None)

    assert score(["spinach"], pantry) == score(["rice"], pantry)


def recipe(n: int, category: str) -> Recipe:
    return Recipe(id=str(n), title=f"Dish {n}", ingredients=("x",), category=category)


def test_no_category_fills_the_whole_list():
    recipes = [recipe(n, "Chicken") for n in range(6)] + [recipe(9, "Vegetarian")]

    picked = rr.diversify(recipes, 5, lambda r: r.category, per_category=3)

    assert [r.category for r in picked] == ["Chicken"] * 3 + ["Vegetarian"] + ["Chicken"]


def test_a_short_list_is_topped_up_in_order_rather_than_left_short():
    recipes = [recipe(n, "Chicken") for n in range(6)]

    picked = rr.diversify(recipes, 5, lambda r: r.category, per_category=2)

    assert [r.id for r in picked] == ["0", "1", "2", "3", "4"]


def test_recipes_with_no_category_are_not_limited():
    recipes = [recipe(n, "") for n in range(6)]

    assert len(rr.diversify(recipes, 5, lambda r: r.category, per_category=1)) == 5


# --- which pantry items get a recipe search ---


def test_five_soonest_are_searched_when_few_are_urgent():
    assert rr.items_to_search([1, 9, 12, 20, 30, 40, 50]) == 5


def test_every_urgent_item_is_searched():
    assert rr.items_to_search([0, 0, 1, 1, 2, 2, 2, 9, 30]) == 7


def test_the_search_is_capped():
    assert rr.items_to_search([0] * 25) == rr.MAX_SEARCH_ITEMS


def test_items_with_no_date_are_not_urgent():
    assert rr.items_to_search([None, None, None, None, None, None, None]) == 5


def test_without_dates_the_minimum_is_searched():
    assert rr.items_to_search(None) == rr.MIN_SEARCH_ITEMS


# --- a recipe for every urgent food ---


def with_ingredients(n: int, *ingredients: str) -> Recipe:
    return Recipe(id=str(n), title=f"Dish {n}", ingredients=tuple(ingredients))


def titles(recipes) -> list[str]:
    return [r.title for r in recipes]


def test_an_urgent_food_with_no_recipe_in_the_top_gets_one():
    pantry = foods(("Spinach", 1), ("Chicken", 1), ("Rice", 20))
    ranked = [
        with_ingredients(1, "chicken", "rice"),
        with_ingredients(2, "rice", "peas"),
        with_ingredients(3, "rice", "corn"),
        with_ingredients(4, "spinach", "feta"),  # the only one that uses the spinach
    ]

    top = rr.cover_urgent(ranked, 3, pantry)[:3]

    assert "Dish 4" in titles(top)
    assert "Dish 1" in titles(top)  # it uses the urgent chicken, so it stays


def test_nothing_changes_when_the_top_already_covers_every_urgent_food():
    pantry = foods(("Spinach", 1), ("Chicken", 1))
    ranked = [
        with_ingredients(1, "spinach"),
        with_ingredients(2, "chicken"),
        with_ingredients(3, "rice"),
    ]

    assert titles(rr.cover_urgent(ranked, 2, pantry)) == ["Dish 1", "Dish 2", "Dish 3"]


def test_an_urgent_food_that_no_recipe_uses_is_left_alone():
    pantry = foods(("Kale", 0), ("Rice", 20))
    ranked = [with_ingredients(1, "rice"), with_ingredients(2, "rice", "peas")]

    assert titles(rr.cover_urgent(ranked, 1, pantry)) == ["Dish 1", "Dish 2"]


def test_fresh_food_is_not_given_a_guaranteed_recipe():
    pantry = foods(("Rice", 20))
    ranked = [with_ingredients(1, "peas"), with_ingredients(2, "rice")]

    assert titles(rr.cover_urgent(ranked, 1, pantry)) == ["Dish 1", "Dish 2"]
