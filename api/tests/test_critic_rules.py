import pytest

from app.agents.critic_rules import check_plan
from app.models import Meal, MealPlan


def plan_with(ingredients: list[str], title: str = "Dinner", extras: list[str] | None = None):
    meal = Meal(id="m1", when="Tonight", title=title, uses=[], ingredients=ingredients)
    return MealPlan(summary="", meals=[meal], extras=extras or [])


def test_passes_when_everything_is_stocked():
    plan = plan_with(["spinach", "chicken thigh", "soy sauce"], extras=["soy sauce"])

    assert check_plan(plan, ["Spinach, bagged", "Chicken thighs"], []) == []


@pytest.mark.parametrize(
    ("ingredient", "pantry"),
    [
        ("tomato", "Tomatoes"),
        ("berry", "Mixed berries"),
        ("egg", "Large Eggs"),
        ("milk", "Milk 2%"),
    ],
)
def test_matches_plurals_and_longer_pantry_names(ingredient, pantry):
    assert check_plan(plan_with([ingredient]), [pantry], []) == []


def test_flags_missing_ingredients():
    problems = check_plan(plan_with(["saffron"]), ["Spinach"], [])

    assert problems == ['"Dinner" needs saffron, which is not in the pantry']


def test_a_different_cut_does_not_count_as_stocked():
    assert check_plan(plan_with(["chicken breast"]), ["Chicken thighs"], [])


def test_extras_count_as_stocked():
    assert check_plan(plan_with(["oats"], extras=["oats"]), [], []) == []


def test_meal_with_no_ingredients_cannot_pass():
    assert check_plan(plan_with([]), ["Spinach"], []) == ['"Dinner" lists no ingredients to check']


@pytest.mark.parametrize(
    ("ingredient", "restriction"),
    [
        ("peanut butter", "peanuts"),
        ("walnuts", "nuts"),
        ("whole milk", "dairy"),
        ("cheddar", "Dairy"),
        ("eggs", "egg"),
        ("soy sauce", "gluten"),
        ("soy sauce", "soy"),
        ("spaghetti", "wheat"),
        ("shrimp", "shellfish"),
        ("salmon fillets", "fish"),
        ("tahini", "sesame"),
        ("cilantro", "cilantro"),
    ],
)
def test_flags_allergens(ingredient, restriction):
    plan = plan_with([ingredient], extras=[ingredient])

    problems = check_plan(plan, [], [restriction])

    assert problems == [f'"Dinner" contains {restriction}: {ingredient}']


@pytest.mark.parametrize(
    ("ingredient", "restriction"),
    [
        ("eggplant", "egg"),
        ("coconut milk", "dairy"),
        ("peanut butter", "dairy"),
        ("oat milk", "milk"),
        ("buckwheat", "wheat"),
        ("nutmeg", "nuts"),
        ("rice", "gluten"),
    ],
)
def test_does_not_flag_lookalike_foods(ingredient, restriction):
    assert check_plan(plan_with([ingredient], extras=[ingredient]), [], [restriction]) == []


def test_allergen_in_the_title_is_caught():
    problems = check_plan(plan_with(["rice"], "Shrimp fried rice", ["rice"]), [], ["shellfish"])

    assert problems == ['"Shrimp fried rice" contains shellfish: Shrimp fried rice']
