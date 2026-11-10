from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.foodkeeper import DEFAULT_DAYS, estimate_best_before, lookup_shelf_life

client = TestClient(app)
BOUGHT = date(2026, 11, 1)


@pytest.mark.parametrize(
    ("name", "storage", "product", "days"),
    [
        ("Chicken thighs", "fridge", "Chicken parts", 1),
        ("Boneless Skinless Chicken Breasts", "fridge", "Chicken parts", 1),
        ("Greek yogurt", "fridge", "Yogurt", 10),
        ("Ground beef", "fridge", "Beef (ground)", 1),
        ("Large White Eggs", "fridge", "Eggs (in shell)", 28),
        ("Penne pasta", "pantry", "Pasta (dry", 730),
        ("Reduced Fat Creamy Jif Peanut Butter", "pantry", "Peanut butter", 450),
        ("Frozen peas", "freezer", "Beans and peas", 240),
        ("Classic Cheese Pizza", "freezer", "Pizza (frozen)", 360),
        ("Crispy Mini Tater Tots", "freezer", "Frozen potato products", 360),
        ("Cheddar cheese", "fridge", "Cheese (hard", 180),
        ("Soy sauce", "pantry", "Soy sauce", 1095),
        ("Sourdough bread", "pantry", "Commercial bread products", 16),
    ],
)
def test_matches_food_names_to_products(name, storage, product, days):
    life = lookup_shelf_life(name, storage)

    assert life.product.startswith(product)
    assert life.days == days


@pytest.mark.parametrize(
    ("name", "storage", "days"),
    [
        ("Bananas", "pantry", 3),  # "When Ripe", so its time once ripe in the fridge
        ("Tomatoes", "pantry", 7),  # the tip says "Until Ripe, then 7 days"
        ("Salt", "pantry", 3650),  # "Indefinitely"
    ],
)
def test_handles_guidance_that_is_not_a_plain_number(name, storage, days):
    assert lookup_shelf_life(name, storage).days == days


def test_milk_says_to_use_the_package_date():
    life = lookup_shelf_life("Whole Milk", "fridge")

    assert life.product.startswith("Milk")
    assert life.days is None
    assert life.needs_package_date


@pytest.mark.parametrize(
    ("name", "storage"),
    [("Earbuds", "pantry"), ("Cold Brew Coffee", "fridge"), ("", "fridge")],
)
def test_returns_nothing_rather_than_a_bad_guess(name, storage):
    assert lookup_shelf_life(name, storage) is None


def test_uses_middle_of_the_range():
    assert lookup_shelf_life("Beef stew cubes", "fridge").days == 4


def test_rounds_the_middle_down_to_whole_days():
    assert lookup_shelf_life("Chicken thighs", "fridge").days == 1
    assert lookup_shelf_life("Pineapple Chunks", "pantry").days == 1


def test_opened_uses_after_opening_guidance():
    assert lookup_shelf_life("Cottage cheese", "fridge").days == 14
    assert lookup_shelf_life("Cottage cheese", "fridge", opened=True).days == 7


def test_opened_halves_when_there_is_no_after_opening_guidance():
    assert lookup_shelf_life("Greek yogurt", "fridge", opened=True).days == 5


def test_falls_back_to_open_food_facts_categories_most_specific_first():
    categories = ["en:dairies", "en:fermented-foods", "en:yogurts"]

    assert lookup_shelf_life("Activia Vanille", "fridge", categories=categories).days == 10


def test_estimate_uses_foodkeeper():
    best_before = estimate_best_before(BOUGHT, "fridge", name="Chicken thighs")

    assert best_before == BOUGHT + timedelta(days=1)


def test_package_date_beats_foodkeeper():
    package = date(2026, 11, 20)

    assert estimate_best_before(BOUGHT, "fridge", package_date=package, name="Yogurt") == package


@pytest.mark.parametrize("name", ["Earbuds", "Whole Milk", None])
def test_estimate_uses_default_when_foodkeeper_has_no_number(name):
    assert estimate_best_before(BOUGHT, "fridge", name=name) == BOUGHT + timedelta(
        days=DEFAULT_DAYS["fridge"]
    )


def test_adding_an_item_estimates_best_before_from_purchase_date():
    body = {"name": "Greek yogurt", "storage": "fridge", "purchasedOn": "2026-11-01"}

    res = client.post("/pantry", json=body)

    assert res.status_code == 201
    assert res.json()["bestBefore"] == "2026-11-11"


def test_adding_an_item_keeps_a_date_the_user_gave():
    body = {
        "name": "Greek yogurt",
        "storage": "fridge",
        "purchasedOn": "2026-11-01",
        "bestBefore": "2026-11-30",
    }

    assert client.post("/pantry", json=body).json()["bestBefore"] == "2026-11-30"
