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
