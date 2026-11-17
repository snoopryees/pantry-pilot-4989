"""Which meals to plan on each weekday: /me/meal-schedule and how the planner keeps to it."""

import json
from datetime import date, timedelta

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agents import graph
from app.main import app
from tests.conftest import sign_in_as

client = TestClient(app)
TODAY = date.today()

DINNERS = [["dinner"]] * 7
EVERY_MEAL = [["breakfast", "lunch", "dinner"]] * 7
PANTRY = [
    {"id": "1", "name": "Spinach", "storage": "fridge", "best_before": TODAY + timedelta(days=1)},
    {"id": "2", "name": "Eggs", "storage": "fridge", "best_before": TODAY + timedelta(days=9)},
]


def weekday_in(days: int) -> int:
    return (TODAY + timedelta(days=days)).weekday()


def only_on(day_offset: int, meals: list[str]) -> list[list[str]]:
    """A schedule with `meals` on the weekday `day_offset` days from today, and nothing else."""
    days = [[] for _ in range(7)]
    days[weekday_in(day_offset)] = meals
    return days


def record_prompts(monkeypatch, reply: dict) -> list[str]:
    prompts: list[str] = []

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=json.dumps(reply))

    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    return prompts


def draft(day: int | None, title: str, meal: str | None = None) -> dict:
    out = {"title": title, "ingredients": ["spinach", "eggs"], "uses": ["Spinach"]}
    if day is not None:
        out["day"] = day
    if meal is not None:
        out["meal"] = meal
    return out


# --- /me/meal-schedule ---


def test_default_is_dinner_every_day():
    assert client.get("/me/meal-schedule").json() == {"days": DINNERS}


def test_saved_schedule_comes_back_tidied():
    days = [["dinner", "breakfast", "dinner"], ["lunch"], [], [], [], [], ["dinner"]]

    res = client.put("/me/meal-schedule", json={"days": days})

    assert res.status_code == 200
    tidied = [["breakfast", "dinner"], ["lunch"], [], [], [], [], ["dinner"]]
    assert res.json() == {"days": tidied}
    assert client.get("/me/meal-schedule").json() == {"days": tidied}


def test_schedule_needs_seven_days_known_meals_and_at_least_one_meal():
    for days in ([["dinner"]] * 6, [["dinner"]] * 8, [["brunch"]] * 7, [[]] * 7):
        assert client.put("/me/meal-schedule", json={"days": days}).status_code == 422, days


def test_users_have_their_own_schedule():
    client.put("/me/meal-schedule", json={"days": EVERY_MEAL})

    sign_in_as("someone-else")

    assert client.get("/me/meal-schedule").json() == {"days": DINNERS}


# --- plan_slots ---


def test_slots_default_to_a_dinner_a_day():
    assert graph.plan_slots(TODAY) == [(day, "dinner") for day in range(7)]


def test_slots_follow_the_weekdays_and_today_only_gets_dinner():
    slots = graph.plan_slots(TODAY, EVERY_MEAL)

    assert slots[0] == (0, "dinner")
    assert slots[1:4] == [(1, "breakfast"), (1, "lunch"), (1, "dinner")]
    assert len(slots) == 1 + 6 * 3


def test_slots_skip_days_with_nothing_planned():
    assert graph.plan_slots(TODAY, only_on(2, ["lunch"])) == [(2, "lunch")]
    # Today's lunch is past planning, so a lunch-only-today schedule plans nothing this week.
    assert graph.plan_slots(TODAY, only_on(0, ["lunch"])) == []


# --- the planner ---


def test_prompt_lists_the_scheduled_meals(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": [draft(2, "Spinach omelette", "breakfast")]})

    graph.run_planner(PANTRY, schedule=only_on(2, ["breakfast", "dinner"]))

    weekday = (TODAY + timedelta(days=2)).strftime("%a")
    assert "Plan exactly these 2 meals" in prompts[0]
    assert f"- day 2 ({weekday}): breakfast, dinner" in prompts[0]
    assert '"meal": "dinner"' in prompts[0]


def test_meals_are_labelled_and_ordered_by_day_and_meal(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [
                draft(1, "Spinach pasta", "dinner"),
                draft(0, "Spinach soup", "dinner"),
                draft(1, "Spinach omelette", "breakfast"),
            ]
        },
    )

    plan = graph.run_planner(PANTRY, schedule=EVERY_MEAL)

    weekday = (TODAY + timedelta(days=1)).strftime("%a")
    assert [(m.day, m.meal, m.when, m.title) for m in plan.meals] == [
        (0, "dinner", "Tonight · Dinner", "Spinach soup"),
        (1, "breakfast", f"{weekday} · Breakfast", "Spinach omelette"),
        (1, "dinner", f"{weekday} · Dinner", "Spinach pasta"),
    ]


def test_meals_outside_the_schedule_and_repeats_are_dropped(monkeypatch):
    record_prompts(
        monkeypatch,
        {
            "meals": [
                draft(2, "Spinach lunch bowl", "lunch"),
                draft(2, "Second lunch", "lunch"),  # slot already filled
                draft(2, "Unasked dinner", "dinner"),  # dinner isn't scheduled
                draft(0, "Tonight's dinner", "dinner"),  # nothing scheduled today
            ]
        },
    )

    plan = graph.run_planner(PANTRY, schedule=only_on(2, ["lunch"]))

    assert [(m.day, m.meal, m.title) for m in plan.meals] == [(2, "lunch", "Spinach lunch bowl")]


def test_meals_without_a_meal_or_day_fill_the_open_slots(monkeypatch):
    record_prompts(
        monkeypatch,
        {"meals": [draft(None, "No day at all"), draft(1, "Day one, no meal named")]},
    )

    plan = graph.run_planner(PANTRY, schedule=EVERY_MEAL)

    assert [(m.day, m.meal) for m in plan.meals] == [(0, "dinner"), (1, "breakfast")]
    assert plan.meals[0].title == "No day at all"


def test_nothing_scheduled_this_week_skips_the_llm(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": []})

    plan = graph.run_planner(PANTRY, schedule=only_on(0, ["breakfast"]))

    assert prompts == []
    assert plan.meals == []
    assert "Profile tab" in plan.summary


def test_plan_endpoint_uses_the_saved_schedule(monkeypatch):
    prompts = record_prompts(monkeypatch, {"meals": [draft(3, "Spinach wrap", "lunch")]})
    client.post("/pantry", json={"name": "Spinach", "storage": "fridge"})
    client.put("/me/meal-schedule", json={"days": only_on(3, ["lunch"])})

    plan = client.get("/plan").json()

    assert "Plan exactly this 1 meal" in prompts[0]
    assert [(m["day"], m["meal"]) for m in plan["meals"]] == [(3, "lunch")]
