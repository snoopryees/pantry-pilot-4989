"""Next shopping trip: the /me/shopping setting, the ranked grocery list, and the critic's
shopping-day rule. The LLM is a fake that returns canned replies."""

import json
from datetime import date, timedelta

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agents import graph
from app.main import app
from tests.conftest import sign_in_as

client = TestClient(app)
TODAY = date.today()


def in_days(days: int) -> date:
    return TODAY + timedelta(days=days)


def item(id: str, name: str, days: int | None) -> dict:
    return {
        "id": id,
        "name": name,
        "storage": "fridge",
        "best_before": None if days is None else in_days(days),
    }


# Sample pantry: spinach goes first, then chicken, then milk. Rice has no date.
PANTRY = [
    item("1", "Milk", 6),
    item("2", "Spinach, bagged", 1),
    item("3", "Chicken thighs", 4),
    item("4", "Rice", None),
]


def record_prompts(monkeypatch, reply: dict) -> list[str]:
    """Make get_llm() return a fake that always gives `reply` and keeps every prompt."""
    prompts: list[str] = []

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=json.dumps(reply))

    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    return prompts


def meal(day: int, title: str, ingredients: list[str], uses: list[str] | None = None) -> dict:
    return {"day": day, "title": title, "ingredients": ingredients, "uses": uses or []}


# --- /me/shopping ---


def save(**settings):
    body = {"shoppingWeekday": None, "shoppingOn": None, "planWithGroceries": True, **settings}
    return client.put("/me/shopping", json=body)


def trip() -> dict:
    return client.get("/me/shopping").json()


def add_receipt_item(name: str, purchased: date, source: str = "upc") -> None:
    body = {"name": name, "storage": "fridge", "source": source}
    body["purchasedOn"] = purchased.isoformat()
    assert client.post("/pantry", json=body).status_code == 201


def test_no_trip_until_a_usual_day_is_picked():
    assert trip() == {
        "shoppingWeekday": None,
        "shoppingEveryWeeks": 1,
        "shoppingOn": None,
        "planWithGroceries": True,
        "outOfStaples": [],
        "nextTrip": None,
        "tripStatus": "none",
        "lastTrip": None,
    }


def test_usual_day_sets_the_next_trip():
    res = save(shoppingWeekday=in_days(2).weekday(), planWithGroceries=False)

    assert res.status_code == 200, res.text
    assert res.json() == trip()
    assert trip()["nextTrip"] == in_days(2).isoformat()
    assert trip()["tripStatus"] == "scheduled"
    assert trip()["planWithGroceries"] is False


def test_a_picked_date_overrides_the_usual_day_until_cleared():
    save(shoppingWeekday=in_days(2).weekday(), shoppingOn=in_days(5).isoformat())
    assert (trip()["nextTrip"], trip()["tripStatus"]) == (in_days(5).isoformat(), "override")

    save(shoppingWeekday=in_days(2).weekday(), shoppingOn=None)
    assert (trip()["nextTrip"], trip()["tripStatus"]) == (in_days(2).isoformat(), "scheduled")


def test_rejects_a_past_date_and_a_weekday_out_of_range():
    assert save(shoppingOn=TODAY.isoformat()).status_code == 200
    assert save(shoppingOn=in_days(-1).isoformat()).status_code == 422
    assert save(shoppingWeekday=7).status_code == 422


def test_a_receipt_counts_as_this_weeks_trip():
    save(shoppingWeekday=TODAY.weekday())
    add_receipt_item("Milk", TODAY)

    assert trip()["lastTrip"] == TODAY.isoformat()
    assert trip()["nextTrip"] == in_days(7).isoformat()


def test_shopping_a_few_days_early_moves_the_next_trip_to_next_week():
    save(shoppingWeekday=in_days(2).weekday())
    add_receipt_item("Milk", TODAY)  # two days before the usual day

    assert trip()["nextTrip"] == in_days(9).isoformat()


def test_shopping_every_two_weeks_puts_the_next_trip_two_weeks_out():
    save(shoppingWeekday=TODAY.weekday(), shoppingEveryWeeks=2)
    add_receipt_item("Milk", TODAY)

    assert trip()["shoppingEveryWeeks"] == 2
    assert trip()["nextTrip"] == in_days(14).isoformat()


def test_a_top_up_between_big_shops_doesnt_move_the_schedule():
    save(shoppingWeekday=TODAY.weekday(), shoppingEveryWeeks=2)
    add_receipt_item("Big shop", in_days(-7))  # next big shop is due a week from today
    add_receipt_item("Milk run", TODAY)

    assert trip()["nextTrip"] == in_days(7).isoformat()
    assert trip()["lastTrip"] == in_days(-7).isoformat()


def test_rejects_shopping_more_than_four_weeks_apart():
    assert save(shoppingWeekday=2, shoppingEveryWeeks=5).status_code == 422
    assert save(shoppingWeekday=2, shoppingEveryWeeks=0).status_code == 422


def test_food_added_by_hand_is_not_a_trip():
    save(shoppingWeekday=in_days(2).weekday())
    add_receipt_item("Leftover soup", TODAY, source="manual")

    assert trip()["lastTrip"] is None
    assert trip()["nextTrip"] == in_days(2).isoformat()


def test_a_missed_trip_is_overdue_and_assumed_for_tomorrow():
    save(shoppingWeekday=in_days(-8).weekday())
    add_receipt_item("Milk", in_days(-8))  # last week's trip; this week's (yesterday) is missing

    assert trip()["tripStatus"] == "overdue"
    assert trip()["nextTrip"] == in_days(1).isoformat()


def test_i_went_shopping_records_a_trip_and_ends_an_override():
    save(shoppingWeekday=TODAY.weekday(), shoppingOn=in_days(3).isoformat())

    res = client.post("/me/shopping/done")

    assert res.status_code == 200, res.text
    assert res.json()["lastTrip"] == TODAY.isoformat()
    assert res.json()["shoppingOn"] is None
    assert res.json()["nextTrip"] == in_days(7).isoformat()


def test_a_receipt_after_picking_a_date_ends_the_override():
    save(shoppingOn=in_days(3).isoformat())
    add_receipt_item("Milk", TODAY)

    assert trip()["tripStatus"] == "none"
    assert trip()["shoppingOn"] is None


def test_saving_shopping_settings_does_not_finish_onboarding():
    save(shoppingWeekday=2)

    assert client.get("/me").json()["onboarded"] is False


def test_users_have_their_own_shopping_settings():
    save(shoppingWeekday=2)

    sign_in_as("someone-else")

    assert trip()["shoppingWeekday"] is None


def test_plan_uses_the_usual_day_with_no_date_picked(monkeypatch):
    plan = {"meals": [meal(0, "Cheese toast", ["cheddar cheese"], ["Cheddar cheese"])]}
    prompts = record_prompts(monkeypatch, plan)
    add_receipt_item("Cheddar cheese", in_days(-8))  # keeps for months, so it's still in date
    save(shoppingWeekday=in_days(-8).weekday())  # missed yesterday, so assumed tomorrow

    body = client.get("/plan").json()

    assert body["shoppingOn"] == in_days(1).isoformat()
    assert "goes shopping on day 1" in prompts[0]


# --- Grocery list ranking ---


def test_grocery_list_is_ranked_by_the_expiry_of_the_food_it_helps_use(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [meal(0, "Rice bowl", ["rice"], ["Rice"])],
            "groceries": [
                {"item": "oats", "uses": ["Milk"]},
                {"item": "napkins", "uses": []},
                {"item": "feta", "uses": ["Spinach, bagged"]},
                {"item": "lemon", "uses": ["Chicken thighs"]},
            ],
        },
    )

    plan = graph.run_planner(PANTRY)

    assert [g.name for g in plan.grocery_list] == ["feta", "lemon", "oats", "napkins"]
    assert plan.extras == ["feta", "lemon", "oats", "napkins"]
    assert plan.grocery_list[0].helps_use[0].label == "Spinach · 1 day"
    assert plan.grocery_list[0].helps_use[0].variant == "urgent"
    assert plan.grocery_list[3].helps_use == []


def test_food_that_expires_before_the_trip_does_not_rank_a_grocery(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [meal(0, "Spinach rice", ["spinach", "rice"], ["Spinach, bagged", "Rice"])],
            "groceries": [
                {"item": "feta", "uses": ["Spinach, bagged"]},  # spinach is gone by day 3
                {"item": "oats", "uses": ["Milk"]},
            ],
        },
    )

    plan = graph.run_planner(PANTRY, shopping_on=in_days(3))

    assert [g.name for g in plan.grocery_list] == ["oats", "feta"]
    assert plan.grocery_list[1].helps_use == []


def test_old_extras_reply_still_makes_a_grocery_list(monkeypatch):
    record_prompts(
        monkeypatch,
        {"meals": [meal(0, "Rice bowl", ["rice", "soy sauce"], ["Rice"])], "extras": ["soy sauce"]},
    )

    plan = graph.run_planner(PANTRY)

    assert [g.name for g in plan.grocery_list] == ["soy sauce"]
    assert plan.critic.startswith("Checked")


# --- Shopping day: prompt, labels and the critic ---


def test_prompt_says_when_the_trip_is_and_what_meals_can_use(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": [meal(0, "Rice bowl", ["rice"], ["Rice"])]})

    graph.run_planner(PANTRY, shopping_on=in_days(3))

    assert f"goes shopping on day 3 ({in_days(3).strftime('%A')})" in prompts[0]
    assert "Meals before day 3" in prompts[0]
    # Soonest-expiring first, so the spinach is cooked before the trip.
    assert prompts[0].index("Spinach, bagged") < prompts[0].index("Chicken thighs")


def test_prompt_with_the_setting_off_keeps_every_meal_to_the_pantry(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": [meal(0, "Rice bowl", ["rice"], ["Rice"])]})

    graph.run_planner(PANTRY, shopping_on=in_days(3), plan_with_groceries=False)

    assert "Every meal must use only pantry items" in prompts[0]
    assert "Meals before day 3" not in prompts[0]


def test_meals_get_day_labels_and_are_marked_after_the_trip(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [
                meal(4, "Chicken & feta", ["chicken thigh", "feta"], ["Chicken thighs"]),
                meal(0, "Spinach rice", ["spinach", "rice"], ["Spinach, bagged", "Rice"]),
            ],
            "groceries": [{"item": "feta", "uses": ["Chicken thighs"]}],
        },
    )

    plan = graph.run_planner(PANTRY, shopping_on=in_days(3))

    assert [m.title for m in plan.meals] == ["Spinach rice", "Chicken & feta"]
    assert plan.meals[0].when == "Tonight · Dinner"
    assert plan.meals[1].when == f"{in_days(4).strftime('%a')} · Dinner"
    assert [m.after_shopping for m in plan.meals] == [False, True]
    assert plan.shopping_on == in_days(3)
    assert plan.critic.startswith("Checked: meals before your shopping trip use only what you have")


def test_critic_rejects_groceries_before_the_trip(monkeypatch):
    prompts = record_prompts(
        monkeypatch,
        {
            "meals": [meal(1, "Spinach & feta", ["spinach", "feta"], ["Spinach, bagged"])],
            "groceries": [{"item": "feta", "uses": ["Spinach, bagged"]}],
        },
    )

    plan = graph.run_planner(PANTRY, shopping_on=in_days(3))

    assert plan.critic.startswith("Could not confirm")
    assert "feta from the grocery list, before the shopping trip" in plan.critic
    assert "before the shopping trip" in prompts[1]  # sent back to the planner to fix


def test_critic_rejects_any_grocery_in_a_meal_when_the_setting_is_off(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [meal(5, "Chicken & feta", ["chicken thigh", "feta"], ["Chicken thighs"])],
            "groceries": [{"item": "feta", "uses": ["Chicken thighs"]}],
        },
    )

    plan = graph.run_planner(PANTRY, shopping_on=in_days(3), plan_with_groceries=False)

    assert plan.critic.startswith("Could not confirm")
    assert "meals must use only what's in the pantry" in plan.critic


def test_setting_off_passes_when_meals_use_only_the_pantry(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [meal(0, "Spinach rice", ["spinach", "rice"], ["Spinach, bagged", "Rice"])],
            "groceries": [{"item": "feta", "uses": ["Chicken thighs"]}],
        },
    )

    plan = graph.run_planner(PANTRY, plan_with_groceries=False)

    assert plan.critic == "Checked: every meal uses only what's in your pantry."
    assert [g.name for g in plan.grocery_list] == ["feta"]


def test_a_past_trip_date_is_ignored(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": [meal(0, "Rice bowl", ["rice"], ["Rice"])]})

    plan = graph.run_planner(PANTRY, shopping_on=in_days(-1))

    assert "goes shopping" not in prompts[0]
    assert plan.shopping_on is None


# --- /plan uses the saved trip ---


def test_plan_endpoint_uses_the_saved_trip(monkeypatch):
    prompts = record_prompts(
        monkeypatch,
        {
            "meals": [
                meal(0, "Spinach & chicken", ["spinach", "chicken thigh"], ["Spinach, bagged"])
            ],
            "groceries": [{"item": "lemon", "uses": ["Chicken thighs"]}],
        },
    )
    for name, days in (("Spinach, bagged", 1), ("Chicken thighs", 4)):
        body = {"name": name, "storage": "fridge", "bestBefore": in_days(days).isoformat()}
        assert client.post("/pantry", json=body).status_code == 201
    save(shoppingOn=in_days(2).isoformat())

    body = client.get("/plan").json()

    assert "goes shopping on day 2" in prompts[0]
    assert body["shoppingOn"] == in_days(2).isoformat()
    assert body["planWithGroceries"] is True
    assert body["groceryList"] == [
        {
            "name": "lemon",
            "helpsUse": [{"label": "Chicken thighs · 4 days", "variant": "soon", "daysLeft": 4}],
            "beforeTrip": False,
        }
    ]
    assert body["meals"][0]["afterShopping"] is False


# --- Kitchen basics (salt, pepper, sugar, water) ---


def test_basics_count_as_in_the_kitchen(monkeypatch):
    ingredients = ["spinach", "1 tsp sea salt", "black pepper to taste", "water"]
    prompts = record_prompts(
        monkeypatch, {"meals": [meal(0, "Wilted spinach", ingredients, ["Spinach, bagged"])]}
    )

    plan = graph.run_planner(PANTRY, schedule=[["dinner"]] * 7)

    assert plan.critic.startswith("Checked"), plan.critic
    assert plan.grocery_list == []
    assert plan.meals[0].need == []
    assert "The kitchen has salt, pepper, sugar and water" in prompts[0]


def test_similar_names_are_not_basics(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [
                meal(0, "Spinach", ["spinach", "brown sugar", "bell pepper"], ["Spinach, bagged"])
            ]
        },
    )

    plan = graph.run_planner(PANTRY)

    assert "needs brown sugar" in plan.critic
    assert "needs bell pepper" in plan.critic


def test_a_basic_the_user_ran_out_of_goes_on_the_grocery_list(monkeypatch):
    # Day 1: the spinach (1 day left) is still good then.
    prompts = record_prompts(
        monkeypatch,
        {"meals": [meal(1, "Salted spinach", ["spinach", "salt"], ["Spinach, bagged"])]},
    )

    plan = graph.run_planner(PANTRY, out_of_staples=["salt"])

    assert plan.critic.startswith("Checked"), plan.critic
    assert [g.name for g in plan.grocery_list] == ["Salt"]
    assert plan.meals[0].need == ["salt"]
    assert "run out of salt" in prompts[0]
    assert "The kitchen has pepper, sugar and water" in prompts[0]


def test_a_basic_the_user_ran_out_of_waits_for_the_trip(monkeypatch):
    record_prompts(
        monkeypatch,
        {"meals": [meal(1, "Salted spinach", ["spinach", "salt"], ["Spinach, bagged"])]},
    )

    plan = graph.run_planner(PANTRY, shopping_on=in_days(3), out_of_staples=["salt"])

    assert "salt from the grocery list, before the shopping trip" in plan.critic


def test_out_of_basics_are_saved_and_cleared_by_a_trip():
    assert save(outOfStaples=["salt", "water", "salt"]).json()["outOfStaples"] == ["salt", "water"]
    # A save without the field (an older web app) leaves them alone.
    assert save(planWithGroceries=False).json()["outOfStaples"] == ["salt", "water"]
    assert save(outOfStaples=["oil"]).status_code == 422

    assert client.post("/me/shopping/done").json()["outOfStaples"] == []


def test_plan_endpoint_uses_the_saved_basics(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": [meal(0, "Cheese toast", ["cheddar"], [])]})
    add_receipt_item("Cheddar cheese", in_days(-1))
    save(outOfStaples=["sugar"])

    client.get("/plan")

    assert "run out of sugar" in prompts[0]
