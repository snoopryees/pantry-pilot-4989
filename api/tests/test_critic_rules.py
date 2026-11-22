from typing import get_args

import pytest

from app.agents.critic_rules import ALLERGENS, DIETS, check_plan, restrictions_for
from app.models import Allergy, Diet, Meal, MealPlan, Preferences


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


def test_every_preference_option_has_a_rule():
    assert set(get_args(Allergy)) <= ALLERGENS.keys()
    assert set(get_args(Diet)) <= DIETS.keys()


@pytest.mark.parametrize(
    ("ingredient", "diet"),
    [
        ("chicken thigh", "vegetarian"),
        ("fish sauce", "vegetarian"),
        ("gelatin", "vegetarian"),
        ("butter", "vegan"),
        ("eggs", "vegan"),
        ("honey", "vegan"),
        ("bacon", "pescatarian"),
        ("bacon", "halal"),
        ("white wine", "halal"),
        ("pork chops", "no pork"),
        ("ground beef", "no beef"),
    ],
)
def test_flags_diet_conflicts(ingredient, diet):
    plan = plan_with([ingredient], extras=[ingredient])

    assert check_plan(plan, [], [diet]) == [f'"Dinner" doesn\'t fit {diet}: {ingredient}']


@pytest.mark.parametrize(
    ("ingredient", "diet"),
    [
        ("salmon", "pescatarian"),
        ("almond milk", "vegan"),
        ("peanut butter", "vegan"),
        ("tofu", "vegan"),
        ("red wine vinegar", "halal"),
        ("chicken", "no pork"),
        ("graham crackers", "no pork"),
        ("eggplant", "vegan"),
    ],
)
def test_allows_foods_that_fit_the_diet(ingredient, diet):
    assert check_plan(plan_with([ingredient], extras=[ingredient]), [], [diet]) == []


def test_mustard_is_an_allergen():
    plan = plan_with(["dijon mustard"], extras=["dijon mustard"])

    assert check_plan(plan, [], ["mustard"]) == ['"Dinner" contains mustard: dijon mustard']


def test_restrictions_combine_allergies_custom_allergies_and_diets():
    prefs = Preferences(
        allergies=["egg"], custom_allergies=["kiwi"], diets=["vegan"], cuisines=["thai"]
    )

    assert restrictions_for(prefs) == ["egg", "kiwi", "vegan"]


def test_first_clash_names_the_broken_restriction():
    from app.agents.critic_rules import first_clash

    assert first_clash(["Pad Thai", "peanuts"], ["dairy", "peanut"]) == "peanut"
    assert first_clash(["Green curry", "coconut milk"], ["dairy"]) is None


def test_named_cheeses_count_as_dairy():
    from app.agents.critic_rules import first_clash

    for cheese in ("feta", "ricotta", "paneer", "halloumi", "brie", "gouda", "mascarpone"):
        assert first_clash([cheese], ["dairy"]) == "dairy", cheese


def test_allergen_in_steps_the_llm_wrote_is_caught():
    plan = plan_with(["noodles"])
    plan.meals[0].steps = ["Boil the noodles.", "Top with crushed peanuts."]

    problems = check_plan(plan, ["Noodles"], ["peanut"])

    assert problems == ['"Dinner" contains peanut: Top with crushed peanuts.']


def test_steps_from_a_themealdb_recipe_are_not_checked():
    # The recipe was filtered before the LLM saw it, and the LLM can't rewrite its method.
    plan = plan_with(["noodles"])
    plan.meals[0].recipe_id = "52"
    plan.meals[0].steps = ["Serve with peanut sauce on the side if you like."]

    assert check_plan(plan, ["Noodles"], ["peanut"]) == []


# --- The grocery list is checked too ---


def test_a_grocery_that_breaks_an_allergy_is_a_problem():
    plan = plan_with(["spinach"], extras=["peanut butter"])

    problems = check_plan(plan, ["Spinach"], ["peanut"])

    assert problems == ["the grocery list has peanut butter, which contains peanut"]


def test_a_grocery_that_breaks_a_diet_reads_as_a_diet():
    plan = plan_with(["spinach"], extras=["bacon"])

    assert check_plan(plan, ["Spinach"], ["vegetarian"]) == [
        "the grocery list has bacon, which doesn't fit vegetarian"
    ]


def test_a_grocery_already_reported_in_a_meal_is_not_reported_twice():
    plan = plan_with(["spinach", "peanut butter"], extras=["peanut butter"])

    problems = check_plan(plan, ["Spinach"], ["peanut"])

    assert len(problems) == 1
    assert problems[0].startswith('"Dinner" contains peanut')
