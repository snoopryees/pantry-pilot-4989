"""Finished cooking: reading TheMealDB's measures, and taking what a meal used out of the pantry."""

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agents import graph
from app.main import app
from app.services import mealdb
from app.services.mealdb import Recipe
from app.services.measures import parse_measure
from tests.conftest import sign_in_as

client = TestClient(app)
TODAY = date.today()


@pytest.mark.parametrize(
    ("measure", "amount"),
    [
        ("1kg", (1000, "g")),
        ("200g (soaked overnight)", (200, "g")),
        ("8 oz", (226.8, "g")),
        ("1.5 l", (1500, "ml")),
        ("1 1/2 cups", (360, "ml")),
        ("1/2 tsp", (2.5, "ml")),
        ("2 tbs", (30, "ml")),
        ("½ cup", (120, "ml")),
        ("1½ cups", (360, "ml")),
        ("1 x 400g tin", (400, "g")),  # the weight beats the count
        ("2 chopped", (2, "count")),
        ("3 cloves", (3, "count")),
        ("2 large", (2, "count")),
        ("to serve", (None, None)),
        ("pinch", (None, None)),
        ("", (None, None)),
    ],
)
def test_measures_become_amounts_in_pantry_units(measure, amount):
    assert parse_measure(measure) == amount


def test_a_recipe_keeps_its_measures(monkeypatch):
    def fake_get(path, params):
        return {
            "meals": [
                {
                    "idMeal": "1",
                    "strMeal": "Soup",
                    "strIngredient1": "Ham",
                    "strMeasure1": "1kg",
                    "strIngredient2": "Bread",
                    "strMeasure2": "to serve",
                }
            ]
        }

    monkeypatch.setattr(mealdb, "_get", fake_get)
    mealdb.recipe.cache_clear()

    rec = mealdb.recipe("1")

    assert rec.measures == ("1kg", "to serve")
    mealdb.recipe.cache_clear()


def test_a_recipe_meal_carries_its_amounts(monkeypatch):
    soup = Recipe(
        id="7",
        title="Pea soup",
        ingredients=("frozen peas", "ham", "bread"),
        measures=("300g", "1kg", "to serve"),
    )
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [soup])
    pantry = [
        {"id": "1", "name": "Frozen peas", "storage": "freezer", "best_before": TODAY},
    ]

    plan = graph.run_planner(
        pantry, schedule=[[]] * TODAY.weekday() + [["dinner"]] + [[]] * (6 - TODAY.weekday())
    )

    amounts = [(a.name, a.text, a.quantity, a.unit) for a in plan.meals[0].amounts]
    assert amounts == [
        ("Frozen peas", "300g", 300, "g"),
        ("Ham", "1kg", 1000, "g"),
        ("Bread", "to serve", None, None),
    ]


# --- /pantry/cook/preview and /pantry/cook ---


def add(name: str, quantity=None, unit=None, days: int | None = 3) -> str:
    body = {"name": name, "storage": "fridge"}
    if quantity is not None:
        body |= {"quantity": quantity, "unit": unit}
    if days is not None:
        body["bestBefore"] = (TODAY + timedelta(days=days)).isoformat()
    res = client.post("/pantry", json=body)
    assert res.status_code == 201
    return res.json()["id"]


def preview(*ingredients: dict) -> list[dict]:
    res = client.post("/pantry/cook/preview", json={"ingredients": list(ingredients)})
    assert res.status_code == 200
    return res.json()


def test_preview_takes_the_recipe_amount_off_a_tracked_item():
    peas = add("Frozen peas", 500, "g")

    [change] = preview({"name": "Frozen peas", "quantity": 300, "unit": "g"})

    assert change == {
        "ingredient": "Frozen peas",
        "itemId": peas,
        "itemName": "Frozen peas",
        "action": "subtract",
        "quantity": 300,
        "unit": "g",
        "left": 200,
        "itemQuantity": 500,
        "itemUnit": "g",
    }


def test_preview_uses_up_an_item_the_recipe_needs_all_of():
    add("Milk 2%", 250, "ml")

    [change] = preview({"name": "milk", "quantity": 480, "unit": "ml"})

    assert change["action"] == "use_up"
    assert change["quantity"] == 250
    assert change["left"] == 0


def test_preview_asks_when_the_amount_cant_be_worked_out():
    add("Spinach, bagged")  # amount not tracked
    add("Flour", 1000, "g")

    changes = preview(
        {"name": "spinach", "quantity": 200, "unit": "g"},
        {"name": "flour", "quantity": 240, "unit": "ml"},  # a cup: volume, not weight
    )

    assert [(c["itemName"], c["action"]) for c in changes] == [
        ("Spinach, bagged", "ask"),
        ("Flour", "ask"),
    ]


def test_preview_leaves_out_staples_and_food_not_in_the_pantry():
    add("Rice", 1000, "g")

    changes = preview({"name": "salt"}, {"name": "saffron"}, {"name": "rice"})

    assert [c["itemName"] for c in changes] == ["Rice"]


def test_preview_takes_from_the_item_expiring_soonest():
    add("Milk", 1000, "ml", days=9)
    soon = add("Milk", 1000, "ml", days=1)

    [change] = preview({"name": "milk", "quantity": 200, "unit": "ml"})

    assert change["itemId"] == soon


def test_cooking_takes_amounts_off_and_uses_items_up():
    peas = add("Frozen peas", 500, "g")
    spinach = add("Spinach, bagged")
    milk = add("Milk", 250, "ml")
    changes = [
        {"itemId": peas, "quantity": 300},
        {"itemId": spinach, "usedUp": True},
        {"itemId": milk, "quantity": 250},
    ]

    res = client.post("/pantry/cook", json={"changes": changes})

    assert res.status_code == 200
    left = {item["name"]: item["quantity"] for item in client.get("/pantry").json()}
    assert left == {"Frozen peas": 200}  # spinach and milk are used up


def test_an_item_left_alone_stays_as_it_is():
    peas = add("Frozen peas", 500, "g")

    client.post("/pantry/cook", json={"changes": []})

    assert client.get("/pantry").json()[0]["id"] == peas


def test_cooking_skips_items_already_used():
    rice = add("Rice", 1000, "g")
    client.post(f"/pantry/{rice}/log", json={"outcome": "used"})

    res = client.post("/pantry/cook", json={"changes": [{"itemId": rice, "quantity": 100}]})

    assert res.status_code == 200
    assert res.json() == []


def test_someone_elses_item_cant_be_cooked():
    rice = add("Rice", 1000, "g")
    sign_in_as("someone-else")

    res = client.post("/pantry/cook", json={"changes": [{"itemId": rice, "quantity": 100}]})

    assert res.status_code == 404
    assert (
        client.post("/pantry/cook/preview", json={"ingredients": [{"name": "rice"}]}).json() == []
    )


# --- Amounts for the meals the LLM plans ---


def llm_plan(monkeypatch, **meal) -> list[str]:
    prompts: list[str] = []

    class LLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            reply = {
                "meals": [
                    {
                        "day": 0,
                        "meal": "dinner",
                        "title": "Spinach omelette",
                        "ingredients": ["Spinach", "eggs"],
                        **meal,
                    }
                ],
                "groceries": [],
            }
            return AIMessage(content=json.dumps(reply))

    monkeypatch.setattr(graph, "get_llm", LLM)
    return prompts


PANTRY = [
    {"id": "1", "name": "Spinach", "storage": "fridge", "best_before": TODAY},
    {"id": "2", "name": "Eggs", "storage": "fridge", "best_before": TODAY + timedelta(days=5)},
]


def tonight_only() -> list[list[str]]:
    days = [[] for _ in range(7)]
    days[TODAY.weekday()] = ["dinner"]
    return days


def test_the_llm_is_asked_for_measures(monkeypatch):
    prompts = llm_plan(monkeypatch)

    graph.run_planner(PANTRY, schedule=tonight_only())

    assert '"measures" says how much of each ingredient' in prompts[0]


def test_an_llm_meal_carries_its_measures_as_amounts(monkeypatch):
    llm_plan(monkeypatch, measures={"spinach": "200 g", "Eggs": "3", "salt": "a pinch"})

    plan = graph.run_planner(PANTRY, schedule=tonight_only())

    amounts = [(a.name, a.text, a.quantity, a.unit) for a in plan.meals[0].amounts]
    assert amounts == [("Spinach", "200 g", 200, "g"), ("eggs", "3", 3, "count")]


def test_measures_sent_as_a_list_follow_the_ingredients(monkeypatch):
    llm_plan(monkeypatch, measures=["150 g", 2])

    plan = graph.run_planner(PANTRY, schedule=tonight_only())

    assert [(a.text, a.unit) for a in plan.meals[0].amounts] == [("150 g", "g"), ("2", "count")]


def test_odd_measures_never_spoil_the_reply(monkeypatch):
    prompts = llm_plan(monkeypatch, measures="lots")

    plan = graph.run_planner(PANTRY, schedule=tonight_only())

    assert len(prompts) == 1  # not retried
    assert plan.meals[0].amounts == []


def test_preview_says_how_much_there_is_when_it_has_to_ask():
    add("Ground pork", 600, "g")

    [change] = preview({"name": "ground pork"})  # the recipe's amount wasn't known

    assert change["action"] == "ask"
    assert (change["itemQuantity"], change["itemUnit"]) == (600, "g")


def test_an_llm_measure_keyed_loosely_still_counts(monkeypatch):
    llm_plan(
        monkeypatch,
        ingredients=["Ground pork", "Spinach"],
        measures={"pork": "300 g", "spinach leaves": "100 g"},
    )

    plan = graph.run_planner(PANTRY, schedule=tonight_only())

    amounts = {a.name: (a.quantity, a.unit) for a in plan.meals[0].amounts}
    assert amounts == {"Ground pork": (300, "g"), "Spinach": (100, "g")}
