"""Whether a pantry item is the food a recipe asks for (foodtext.covers / same_food)."""

import pytest

from app.agents.critic_rules import in_pantry
from app.services.foodtext import food_name, same_food


@pytest.mark.parametrize(
    ("ingredient", "item"),
    [
        ("Potatoes", "Russet potatoes"),
        ("Milk", "Milk 2%, 4 L"),
        ("Spinach", "Spinach, bagged"),
        ("Spinach", "Baby spinach"),
        ("Chicken", "Chicken thighs"),
        ("Chicken Thighs", "Boneless chicken thighs"),
        ("Pork", "Pork chops"),
        ("Eggs", "Large eggs"),
        ("Cheese", "Cheddar cheese, sliced"),
        ("Beef", "Ground beef"),
        ("Butter", "Butter, unsalted"),
        ("Peanut Butter", "Smooth peanut butter"),
        ("Chicken Stock", "Chicken stock cubes"),
        ("Beans", "Canned beans with pork in tomato sauce"),
        ("Tuna", "Tuna in water"),
    ],
)
def test_the_same_food_counts(ingredient, item):
    assert in_pantry(ingredient, [item])


@pytest.mark.parametrize(
    ("ingredient", "item"),
    [
        # From the demo run-through: snacks were taken for the food in their name.
        ("Potatoes", "Potato chips"),
        ("Milk", "Merci milk chocolate"),
        ("Butter", "Peanut butter"),
        ("Tomato", "Tomato ketchup"),
        ("Garlic", "Garlic bread"),
        ("Apple", "Apple juice"),
        ("Milk", "Coconut milk"),
        ("Cheese", "Cream cheese"),
        # From the second run-through: what it comes in isn't the food.
        ("Tomato sauce", "Canned beans with pork in tomato sauce"),
        ("Pork", "Canned beans with pork in tomato sauce"),
    ],
)
def test_a_product_named_after_a_food_is_not_that_food(ingredient, item):
    assert not in_pantry(ingredient, [item])


def test_the_ranking_match_works_either_way_round():
    assert same_food(food_name("Chicken"), food_name("Chicken thighs"))
    assert same_food(food_name("Chicken thighs"), food_name("Chicken"))
    assert not same_food(food_name("Chicken"), food_name("Chicken stock"))
    assert not same_food(food_name("Milk"), food_name("Milk chocolate"))


def test_an_empty_name_matches_nothing():
    assert not in_pantry("", ["Milk"])
    assert not same_food(food_name(""), food_name("Milk"))
