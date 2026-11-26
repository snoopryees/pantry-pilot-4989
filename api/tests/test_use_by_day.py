"""A meal only uses pantry food that is still within its best-before date on the meal's day.

Chicken with 2 days left can go in a meal today, tomorrow or the day after, never later.
"""

import json
from datetime import date, timedelta

from langchain_core.messages import AIMessage

from app.agents import graph
from app.agents.critic_rules import check_plan
from app.models import Meal, MealPlan
from app.services.mealdb import Recipe
from app.services.recipe_assign import assign_recipes, good_on, spare_recipes

TODAY = date.today()


def item(id: str, name: str, days: int | None) -> dict:
    best_before = None if days is None else TODAY + timedelta(days=days)
    return {"id": id, "name": name, "storage": "fridge", "best_before": best_before}


def recipe(id: str, *ingredients: str) -> Recipe:
    return Recipe(id=id, title=f"Dish {id}", ingredients=ingredients, category="Chicken")


# --- Which food is still good on a day ---


def test_food_is_good_up_to_its_last_day():
    names = ["Chicken thighs", "Rice", "Milk"]
    days = [2, None, 0]

    assert good_on(0, names, days) == names
    assert good_on(2, names, days) == ["Chicken thighs", "Rice"]
    assert good_on(3, names, days) == ["Rice"]  # undated food never runs out


def test_without_days_everything_counts():
    assert good_on(9, ["Rice"], None) == ["Rice"]


# --- Recipes ---


def test_a_recipe_isnt_given_a_day_after_its_food_runs_out():
    chicken = recipe("c", "chicken thighs")
    slots = [(3, "dinner")]

    # Groceries off: the chicken (2 days left) is gone by day 3, and nothing can be bought.
    assigned = assign_recipes(slots, [chicken], ["Chicken thighs"], None, pantry_days=[2])

    assert assigned == {}


def test_the_same_recipe_fits_while_its_food_is_good():
    chicken = recipe("c", "chicken thighs")

    assigned = assign_recipes([(2, "dinner")], [chicken], ["Chicken thighs"], None, pantry_days=[2])

    assert list(assigned) == [(2, "dinner")]


def test_the_soonest_meal_gets_the_recipe_using_food_about_to_expire():
    chicken = recipe("c", "chicken thighs")
    rice = recipe("r", "rice")
    slots = [(0, "dinner"), (1, "dinner"), (2, "dinner"), (3, "dinner")]

    assigned = assign_recipes(
        slots, [chicken, rice], ["Chicken thighs", "Rice"], None, pantry_days=[1, None]
    )

    assert assigned[(0, "dinner")].id == "c"
    assert all(r.id != "c" for slot, r in assigned.items() if slot[0] > 1)


def test_alternatives_follow_the_same_rule():
    planned = recipe("p", "rice")
    chicken = recipe("c", "chicken thighs")
    assigned = {(3, "dinner"): planned}

    spares = spare_recipes(
        [(3, "dinner")],
        [planned, chicken],
        assigned,
        ["Rice", "Chicken thighs"],
        None,
        pantry_days=[None, 2],
    )

    assert spares == {}


# --- The critic, for the LLM's meals ---


def meal_on(day: int, ingredients: list[str]) -> MealPlan:
    meal = Meal(
        id="m1", when=f"Day {day}", title="Chicken stir-fry", uses=[], ingredients=ingredients
    )
    meal.day = day
    return MealPlan(summary="", meals=[meal])


def test_the_critic_refuses_food_past_its_date_on_the_meals_day():
    problems = check_plan(meal_on(3, ["chicken thighs"]), ["Chicken thighs"], [], 0, (), [2])

    assert len(problems) == 1
    assert "past its best-before date by then" in problems[0]


def test_the_critic_accepts_it_on_its_last_good_day():
    assert check_plan(meal_on(2, ["chicken thighs"]), ["Chicken thighs"], [], 0, (), [2]) == []


def test_food_bought_fresh_on_the_grocery_list_is_fine_later():
    plan = meal_on(3, ["chicken thighs"])
    plan.extras = ["chicken thighs"]

    assert check_plan(plan, ["Chicken thighs"], [], 0, (), [2]) == []


# --- Through the planner ---


class LLM:
    """Plans chicken for day 3, though it runs out after day 1, until told why it can't."""

    def __init__(self):
        self.prompts: list[str] = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        late = len(self.prompts) == 1
        reply = {
            "meals": [
                {
                    "day": 3 if late else 1,
                    "meal": "dinner",
                    "title": "Chicken rice",
                    "ingredients": ["chicken thighs", "rice"],
                    "uses": ["Chicken thighs", "Rice"],
                }
            ],
            "groceries": [],
        }
        return AIMessage(content=json.dumps(reply))


def test_the_llm_is_told_the_rule_and_sent_back_when_it_breaks_it(monkeypatch):
    llm = LLM()
    monkeypatch.setattr(graph, "get_llm", lambda: llm)
    pantry = [item("1", "Chicken thighs", 1), item("2", "Rice", None)]
    days = [[] for _ in range(7)]
    for offset in (1, 3):
        days[(TODAY + timedelta(days=offset)).weekday()] = ["dinner"]

    plan = graph.run_planner(pantry, schedule=days, plan_with_groceries=False)

    assert '"2 days left" means\n  day 0, 1 or 2' in llm.prompts[0]
    assert "past its best-before date by then" in llm.prompts[1]  # the retry says why
    assert [m.day for m in plan.meals] == [1]
    assert plan.critic.startswith("Checked")


def test_a_recipe_meal_after_its_food_runs_out_lists_it_to_buy(monkeypatch):
    soup = Recipe(id="7", title="Chicken soup", ingredients=("chicken thighs", "rice"))
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [soup])
    pantry = [item("1", "Chicken thighs", 1), item("2", "Rice", None)]
    days = [[] for _ in range(7)]
    days[(TODAY + timedelta(days=3)).weekday()] = ["dinner"]

    plan = graph.run_planner(pantry, schedule=days)

    meal = plan.meals[0]
    assert meal.day == 3
    assert meal.need == ["Chicken thighs"]  # the pantry's runs out after day 1
    assert [u.label.split(" · ")[0] for u in meal.uses] == ["Rice"]
    assert "Chicken thighs" in plan.extras


# --- The LLM's meals: buy it fresh rather than send the plan back ---


class LateChickenLLM:
    """Always plans chicken for day 3, though the pantry's runs out after day 1."""

    def __init__(self):
        self.prompts: list[str] = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        reply = {
            "meals": [
                {
                    "day": 3,
                    "meal": "dinner",
                    "title": "Chicken rice",
                    "ingredients": ["chicken thighs", "rice"],
                    "uses": ["Rice"],
                }
            ],
            "groceries": [],
        }
        return AIMessage(content=json.dumps(reply))


def day_3_dinner() -> list[list[str]]:
    days = [[] for _ in range(7)]
    days[(TODAY + timedelta(days=3)).weekday()] = ["dinner"]
    return days


def test_food_gone_off_by_then_is_bought_fresh_when_groceries_are_allowed(monkeypatch):
    llm = LateChickenLLM()
    monkeypatch.setattr(graph, "get_llm", lambda: llm)
    pantry = [item("1", "Chicken thighs", 1), item("2", "Rice", None)]

    plan = graph.run_planner(pantry, schedule=day_3_dinner())  # no trip: groceries any day

    assert len(llm.prompts) == 1  # not sent back three times
    assert plan.critic.startswith("Checked")
    assert "chicken thighs" in [name.lower() for name in plan.extras]
    assert plan.meals[0].need == ["chicken thighs"]


def test_before_the_trip_it_is_still_sent_back(monkeypatch):
    llm = LateChickenLLM()
    monkeypatch.setattr(graph, "get_llm", lambda: llm)
    pantry = [item("1", "Chicken thighs", 1), item("2", "Rice", None)]

    plan = graph.run_planner(pantry, schedule=day_3_dinner(), shopping_on=TODAY + timedelta(days=5))

    assert len(llm.prompts) == graph.MAX_REVISIONS
    assert "past its best-before date by then" in plan.critic


def test_the_prompt_gives_each_items_last_day():
    pantry = [
        item("1", "Spinach", 0),
        item("2", "Milk", 1),
        item("3", "Eggs", 4),
        item("4", "Rice", None),
    ]

    prompt = graph.build_prompt(graph.rank_by_expiry(pantry, TODAY), [], [], TODAY)

    assert "- Spinach (fridge, 0 days left: day 0 only)" in prompt
    assert "- Milk (fridge, 1 day left: use by day 1)" in prompt
    assert "- Eggs (fridge, 4 days left: use by day 4)" in prompt
    assert "- Rice (fridge, no date)" in prompt


def test_each_day_in_the_prompt_names_the_food_gone_by_then():
    pantry = [item("1", "Spinach", 0), item("2", "Milk", 2), item("3", "Rice", None)]
    slots = [(0, "dinner"), (1, "dinner"), (3, "dinner")]

    prompt = graph.build_prompt(graph.rank_by_expiry(pantry, TODAY), [], [], TODAY, slots=slots)

    assert "- day 0 (tonight): dinner\n" in prompt
    assert "dinner (gone by then, don't use: Spinach)" in prompt  # day 1
    assert "dinner (gone by then, don't use: Spinach, Milk)" in prompt  # day 3


def draft(day: int, title: str, *ingredients: str) -> graph.DraftMeal:
    return graph.DraftMeal(day=day, meal="dinner", title=title, ingredients=list(ingredients))


def test_meals_are_moved_so_the_food_that_runs_out_first_is_cooked_first():
    pantry = [item("1", "Spinach", 0), item("2", "Chicken thighs", 2), item("3", "Rice", None)]
    meals = [
        draft(0, "Rice bowl", "rice"),
        draft(1, "Chicken rice", "chicken thighs", "rice"),
        draft(2, "Spinach omelette", "spinach"),
    ]

    moved = graph.reorder_by_expiry(meals, pantry, TODAY)

    assert {m.title: m.day for m in moved} == {
        "Spinach omelette": 0,  # spinach is gone after today
        "Chicken rice": 1,
        "Rice bowl": 2,  # rice keeps
    }


def test_a_breakfast_never_moves_to_a_dinner():
    pantry = [item("1", "Milk", 0)]
    breakfast = graph.DraftMeal(day=1, meal="breakfast", title="Porridge", ingredients=["milk"])
    dinner = graph.DraftMeal(day=0, meal="dinner", title="Toast", ingredients=["bread"])

    moved = graph.reorder_by_expiry([breakfast, dinner], pantry, TODAY)

    assert [(m.title, m.meal, m.day) for m in moved] == [
        ("Porridge", "breakfast", 1),
        ("Toast", "dinner", 0),
    ]
