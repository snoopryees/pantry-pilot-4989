"""Planner tests. The LLM is replaced by a fake that returns canned replies, so no API or
Ollama is needed and no quota is used."""

import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel
from langchain_core.messages import AIMessage

from app.agents import graph
from app.main import app
from app.services.mealdb import Recipe

client = TestClient(app)
TODAY = date.today()

GOOD_PLAN = {
    "meals": [
        {
            "when": "Tonight · Dinner",
            "title": "Spinach & chicken stir-fry",
            "ingredients": ["spinach", "chicken thigh", "soy sauce"],
            "uses": ["Spinach, bagged", "Chicken thighs"],
        }
    ],
    "extras": ["soy sauce"],
}


def use_fake_llm(monkeypatch, *replies: str) -> FakeListChatModel:
    """Make get_llm() return a fake that gives these replies in order."""
    fake = FakeListChatModel(responses=list(replies))
    monkeypatch.setattr(graph, "get_llm", lambda: fake)
    return fake


def add(name: str, days: int | None, storage: str = "fridge") -> None:
    body = {"name": name, "storage": storage}
    if days is not None:
        body["bestBefore"] = (TODAY + timedelta(days=days)).isoformat()
    assert client.post("/pantry", json=body).status_code == 201


def test_plan_uses_llm_reply_and_passes_critic(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    body = client.get("/plan").json()

    assert body["meals"][0]["title"] == "Spinach & chicken stir-fry"
    assert body["critic"].startswith("Checked")
    assert body["summary"] == "Uses 2 of the 2 items expiring this week"


def test_chips_come_from_pantry_dates_not_llm(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    add("Spinach, bagged", 1)
    add("Chicken thighs", 4)

    uses = client.get("/plan").json()["meals"][0]["uses"]

    assert uses == [
        {"label": "Spinach · 1 day", "variant": "urgent", "daysLeft": 1},
        {"label": "Chicken thighs · 4 days", "variant": "soon", "daysLeft": 4},
    ]  # daysLeft lets a plan saved in the browser count down day by day


def test_chips_say_today_and_past_date_like_the_web_app(monkeypatch):
    plan = {**GOOD_PLAN, "meals": [{**GOOD_PLAN["meals"][0], "uses": ["Spinach, bagged"]}]}
    use_fake_llm(monkeypatch, json.dumps(plan))
    add("Spinach, bagged", 0)

    uses = client.get("/plan").json()["meals"][0]["uses"]

    assert [u["label"] for u in uses] == ["Spinach · Today"]
    milk = {"id": "m", "name": "Milk", "best_before": TODAY - timedelta(days=2)}
    assert graph._use_chip(milk, TODAY).label == "Milk · Past date"


def test_two_pantry_rows_of_one_food_show_one_chip_with_the_soonest_date(monkeypatch):
    # The demo pantry had bagged spinach from before and more spinach from the receipt.
    plan = {
        **GOOD_PLAN,
        "meals": [{**GOOD_PLAN["meals"][0], "uses": ["Spinach", "Spinach, bagged"]}],
    }
    use_fake_llm(monkeypatch, json.dumps(plan))
    add("Spinach", 4)
    add("Spinach, bagged", 1)

    body = client.get("/plan").json()

    assert [u["label"] for u in body["meals"][0]["uses"]] == ["Spinach · 1 day"]
    assert body["summary"] == "Uses 2 of the 2 items expiring this week"  # both still count


def test_each_ingredient_shows_only_its_soonest_pantry_item():
    # Second run-through: Fašírky's "Milk" showed Milk 2% and a chocolate milk.
    recipe = Recipe(id="1", title="Fašírky", ingredients=["Milk", "Onion"], measures=["", ""])
    pantry = [
        {"id": "a", "name": "Chocolate milk", "best_before": TODAY + timedelta(days=5)},
        {"id": "b", "name": "Milk 2%, 4 L", "best_before": TODAY + timedelta(days=4)},
        {"id": "c", "name": "Onion", "best_before": TODAY + timedelta(days=30)},
    ]
    meal, used = graph._build_meal(
        "m1",
        graph.DraftMeal(title=recipe.title, recipe_id="1"),
        recipe,
        (0, "dinner"),
        pantry,
        [item["name"] for item in pantry],
        TODAY,
        None,
        set(),
    )

    assert [item["id"] for item in used] == ["b", "c"]
    assert [chip.label for chip in meal.uses] == ["Milk 2% · 4 days", "Onion · 30 days"]


def test_a_recipe_does_not_use_up_a_snack_named_after_its_food():
    recipe = Recipe(
        id="1", title="Potato Gratin", ingredients=["Potatoes", "Milk"], measures=["1kg", "300ml"]
    )
    pantry = [
        {"id": "a", "name": "Potato chips", "best_before": TODAY + timedelta(days=60)},
        {"id": "b", "name": "Potato chips", "best_before": TODAY + timedelta(days=60)},
        {"id": "c", "name": "Merci milk chocolate", "best_before": TODAY + timedelta(days=200)},
        {"id": "d", "name": "Russet potatoes", "best_before": TODAY + timedelta(days=30)},
    ]
    names = [item["name"] for item in pantry]
    meal, used = graph._build_meal(
        "m1",
        graph.DraftMeal(title=recipe.title, recipe_id="1"),
        recipe,
        (0, "dinner"),
        pantry,
        names,
        TODAY,
        None,
        set(),
    )

    assert [item["id"] for item in used] == ["d"]
    assert meal.have == ["Potatoes"]
    assert meal.need == ["Milk"]


def test_food_past_its_date_is_left_out_of_the_plan(monkeypatch):
    # The user hasn't said it's still good ("It's still good" moves the date to tomorrow).
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)
    add("Old milk", -3)

    client.get("/plan")

    assert "Spinach, bagged" in prompts[0]
    assert "Old milk" not in prompts[0]


def test_nothing_to_plan_when_everything_is_past_its_date(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    add("Old milk", -3)

    body = client.get("/plan").json()

    assert body["meals"] == []
    assert "past its best-before" in body["summary"]


def test_reply_wrapped_in_code_fence_is_accepted(monkeypatch):
    use_fake_llm(monkeypatch, f"Here you go:\n```json\n{json.dumps(GOOD_PLAN)}\n```")
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    assert client.get("/plan").json()["critic"].startswith("Checked")


def test_bad_reply_is_retried(monkeypatch):
    fake = use_fake_llm(monkeypatch, "sorry, I can't do JSON", json.dumps(GOOD_PLAN))
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    body = client.get("/plan").json()

    assert body["critic"].startswith("Checked")
    assert fake.i == 0  # both replies were used (the fake wraps back to the start)


def test_retry_prompt_says_why_the_reply_was_unreadable(monkeypatch):
    prompts: list[str] = []
    replies = iter(["sorry, I can't do JSON", json.dumps(GOOD_PLAN)])

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=next(replies))

    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    assert client.get("/plan").json()["critic"].startswith("Checked")
    assert "wasn't JSON in the required shape" in prompts[1]


def test_missing_ingredient_is_sent_back_then_reported(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    add("Chicken thighs", 2)  # no spinach in the pantry

    body = client.get("/plan").json()

    assert body["critic"].startswith("Could not confirm")
    assert "spinach" in body["critic"]


def test_retry_prompt_lists_the_critics_problems(monkeypatch):
    prompts: list[str] = []

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=json.dumps(GOOD_PLAN))

    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    add("Chicken thighs", 2)  # no spinach, so every attempt is rejected

    client.get("/plan")

    assert len(prompts) == graph.MAX_REVISIONS
    assert "Your last plan was rejected" not in prompts[0]
    assert "needs spinach" in prompts[1]


def test_empty_pantry_skips_the_llm(monkeypatch):
    def fail():
        raise AssertionError("LLM should not be called")

    monkeypatch.setattr(graph, "get_llm", fail)

    body = client.get("/plan").json()

    assert body["meals"] == []
    assert body["summary"].startswith("Add food")


def test_rank_by_expiry_puts_undated_items_last():
    pantry = [
        {"name": "Rice", "best_before": None},
        {"name": "Milk", "best_before": TODAY + timedelta(days=4)},
        {"name": "Spinach", "best_before": TODAY + timedelta(days=1)},
    ]
    assert [i["name"] for i in graph.rank_by_expiry(pantry, TODAY)] == ["Spinach", "Milk", "Rice"]


@pytest.mark.parametrize(
    ("days", "variant"),
    [(None, "neutral"), (-1, "urgent"), (2, "urgent"), (3, "soon"), (4, "soon"), (5, "fresh")],
)
def test_chip_variant_matches_web_app(days, variant):
    assert graph.chip_variant(days) == variant


def test_a_recipe_the_pantry_covers_fills_a_slot_with_no_llm_call(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    stir_fry = Recipe(id="2", title="Chicken stir-fry", ingredients=("chicken thighs", "spinach"))
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [stir_fry])
    only_dinner_tonight()
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    meals = client.get("/plan").json()["meals"]

    assert [m["recipeId"] for m in meals] == ["2"]
    assert prompts == []  # every meal had a recipe, so the LLM wasn't asked


def test_recipes_are_searched_soonest_expiring_first(monkeypatch):
    searched: list[list[str]] = []
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: searched.append(names) or [])
    add("Penne pasta", None, storage="pantry")
    add("Chicken thighs", 2)
    add("Spinach, bagged", 1)

    client.get("/plan")

    assert searched == [["Spinach, bagged", "Chicken thighs", "Penne pasta"]]


def test_gemini_style_block_reply_is_accepted(monkeypatch):
    """Gemini returns a list of content blocks, sometimes with a thinking block first."""

    class BlockLLM:
        def invoke(self, prompt):
            return AIMessage(
                content=[
                    {"type": "thinking", "thinking": "Spinach is most urgent {not json}"},
                    {"type": "text", "text": json.dumps(GOOD_PLAN)},
                ]
            )

    monkeypatch.setattr(graph, "get_llm", BlockLLM)
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    body = client.get("/plan").json()

    assert body["meals"][0]["title"] == "Spinach & chicken stir-fry"
    assert body["critic"].startswith("Checked")


def test_cuisines_are_offered_in_the_prompt(monkeypatch):
    prompts: list[str] = []

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=json.dumps(GOOD_PLAN))

    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    pantry = [{"id": "1", "name": "Spinach, bagged", "storage": "fridge", "best_before": None}]

    graph.run_planner(pantry, cuisines=["thai", "korean"])

    assert "likes thai, korean food" in prompts[0]


def test_unreachable_llm_gives_a_friendly_503_and_logs_the_cause(monkeypatch, caplog):
    class DownLLM:
        def invoke(self, prompt):
            raise httpx.ConnectError("No connection could be made")

    monkeypatch.setattr(graph, "get_llm", DownLLM)
    add("Spinach, bagged", 1)

    res = client.get("/plan")

    assert res.status_code == 503
    assert res.json()["detail"] == "Couldn't make a meal plan right now. Try again in a minute."
    # Setup hints and the raw error go to the server log, not to the person using the app.
    assert "api/.env" in caplog.text
    assert "ConnectError" in caplog.text


def recording_llm(monkeypatch, reply: dict) -> list[str]:
    """Make get_llm() return a fake that gives this reply and records every prompt."""
    prompts: list[str] = []

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=json.dumps(reply))

    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    return prompts


PAD_THAI = Recipe(id="10", title="Pad Thai", ingredients=("noodles", "peanuts", "egg"), area="Thai")
GREEK_SALAD = Recipe(id="11", title="Greek salad", ingredients=("feta", "tomato"), area="Greek")
CURRY = Recipe(
    id="12", title="Green curry", ingredients=("chicken", "coconut milk", "spinach"), area="Thai"
)


def test_recipes_that_break_an_allergy_are_never_planned(monkeypatch):
    recording_llm(monkeypatch, GOOD_PLAN)
    monkeypatch.setattr(
        graph, "find_recipes", lambda names, **kwargs: [PAD_THAI, GREEK_SALAD, CURRY]
    )
    pantry = [{"id": "1", "name": "Spinach, bagged", "storage": "fridge", "best_before": None}]

    plan = graph.run_planner(pantry, restrictions=["peanut", "dairy"])

    # Pad Thai has peanuts and the Greek salad has feta; coconut milk isn't dairy.
    assert {m.recipe_id for m in plan.meals} - {None} == {"12"}


def test_recipes_that_break_a_diet_are_dropped():
    kept = graph.suitable_recipes([PAD_THAI, GREEK_SALAD, CURRY], ["vegetarian"])

    assert [r.title for r in kept] == ["Pad Thai", "Greek salad"]


def test_suitable_recipes_keep_the_order_find_recipes_gave():
    kept = graph.suitable_recipes([GREEK_SALAD, PAD_THAI, CURRY], [])

    assert [r.title for r in kept] == ["Greek salad", "Pad Thai", "Green curry"]


def test_meal_given_a_recipe_carries_its_photo_and_the_llm_cannot_attach_one(monkeypatch):
    curry = Recipe(
        id="12",
        title="Green curry",
        ingredients=("chicken thighs", "spinach"),
        image="https://www.themealdb.com/images/media/meals/curry.jpg",
    )
    plan = {
        "meals": [
            {**GOOD_PLAN["meals"][0], "title": "Copied curry", "recipe_id": "12"},
            {**GOOD_PLAN["meals"][0], "title": "Made-up dish", "recipe_id": "999"},
        ],
        "extras": ["soy sauce"],
    }
    recording_llm(monkeypatch, plan)
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [curry])
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    meals = client.get("/plan").json()["meals"]

    assert meals[0]["recipeId"] == "12"
    assert meals[0]["image"] == curry.image
    # The LLM's own meals never carry a recipe, so they can't show another dish's photo.
    assert all(m["recipeId"] is None and m["image"] is None for m in meals[1:])


def test_allergies_and_diets_both_remove_recipes():
    satay = Recipe(id="20", title="Chicken satay", ingredients=("chicken", "peanut"), area="Thai")
    larb = Recipe(id="21", title="Pork larb", ingredients=("pork", "lime"), area="Thai")
    tofu = Recipe(id="22", title="Tofu stir-fry", ingredients=("tofu", "rice"), area="Chinese")
    salad = Recipe(id="23", title="Herb salad", ingredients=("lettuce", "mint"), area="Thai")

    kept = graph.suitable_recipes([satay, larb, tofu, salad], restrictions=["peanut", "no pork"])

    # Satay breaks the allergy, larb breaks the diet: both gone, however Thai they are.
    assert [r.title for r in kept] == ["Tofu stir-fry", "Herb salad"]


def test_recipes_are_filtered_before_the_list_is_cut(monkeypatch):
    recording_llm(monkeypatch, GOOD_PLAN)
    peanutty = [Recipe(id=f"p{n}", title=f"Satay {n}", ingredients=("peanut",)) for n in range(40)]
    fine = Recipe(id="ok", title="Plain rice", ingredients=("rice",))
    limits: list = []

    def fake_find(names, **kwargs):
        limits.append(kwargs.get("limit"))
        return [*peanutty, fine]

    monkeypatch.setattr(graph, "find_recipes", fake_find)
    pantry = [{"id": "1", "name": "Rice", "storage": "pantry", "best_before": None}]

    plan = graph.run_planner(pantry, restrictions=["peanut"])

    # 40 peanut recipes ahead of it don't push the one safe recipe out.
    assert limits == [None]
    assert plan.meals[0].recipe_id == "ok"


def test_run_planner_searches_the_users_cuisines(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    calls: list[dict] = []
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: calls.append(kwargs) or [])
    pantry = [{"id": "1", "name": "Spinach, bagged", "storage": "fridge", "best_before": None}]

    graph.run_planner(pantry, cuisines=["korean", "thai"])

    assert calls[0]["cuisines"] == ["korean", "thai"]


def test_each_meal_says_what_you_have_and_what_to_buy(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))  # spinach, chicken thigh, soy sauce
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    meal = client.get("/plan").json()["meals"][0]

    assert meal["have"] == ["spinach", "chicken thigh"]
    assert meal["need"] == ["soy sauce"]


def test_steps_come_from_the_recipe_when_there_is_one(monkeypatch):
    curry = Recipe(
        id="12",
        title="Green curry",
        ingredients=("chicken thighs", "spinach"),
        steps=("Fry the paste.", "Add the chicken.", "Stir in the spinach."),
    )
    plan = {
        "meals": [
            {**GOOD_PLAN["meals"][0], "title": "Quick stir-fry", "steps": ["Chop.", "Fry."]},
        ],
        "extras": ["soy sauce"],
    }
    recording_llm(monkeypatch, plan)
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [curry])
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    meals = client.get("/plan").json()["meals"]
    from_recipe = meals[0]
    invented = next(m for m in meals if m["title"] == "Quick stir-fry")

    assert from_recipe["steps"] == ["Fry the paste.", "Add the chicken.", "Stir in the spinach."]
    assert from_recipe["recipeUrl"] == "https://www.themealdb.com/meal/12"
    assert invented["steps"] == ["Chop.", "Fry."]
    assert invented["recipeUrl"] is None


def test_steps_are_capped(monkeypatch):
    plan = {"meals": [{**GOOD_PLAN["meals"][0], "steps": [f"Step {n}" for n in range(30)]}]}
    use_fake_llm(monkeypatch, json.dumps({**GOOD_PLAN, **plan}))
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    assert len(client.get("/plan").json()["meals"][0]["steps"]) == graph.MAX_STEPS


def test_prompt_asks_for_steps(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    add("Spinach, bagged", 1)

    client.get("/plan")

    assert '"steps"' in prompts[0]


def test_draft_drops_the_prompt_note_a_model_copies_into_names():
    # The prompt lists "- Chicken thighs (fridge, 3 days left)"; models sometimes copy all of it.
    draft = graph.DraftPlan.model_validate(
        {
            "meals": [
                {
                    "title": "Chicken and spinach",
                    "ingredients": ["Chicken thighs (fridge, -4 days left)", "Milk 2%, 4 L"],
                    "uses": ["Spinach, bagged (Fridge, no date)"],
                }
            ],
            "groceries": [{"item": "Garlic", "uses": ["Spaghetti (pantry, 26 days left)"]}],
        }
    )
    assert draft.meals[0].ingredients == ["Chicken thighs", "Milk 2%, 4 L"]
    assert draft.meals[0].uses == ["Spinach, bagged"]
    assert draft.groceries[0].uses == ["Spaghetti"]


# --- A recipe is shown as TheMealDB wrote it ---

SPLIT_PEA_SOUP = Recipe(
    id="7",
    title="Split pea soup",
    ingredients=("ham", "split peas", "onions", "carrots", "frozen peas", "salt"),
    steps=("Boil the ham.", "Add the peas."),
)


def soup_plan(**changes) -> dict:
    meal = {
        "day": 0,
        "meal": "dinner",
        "title": "Split Pea Soup with Spinach",
        "recipe_id": "7",
        # What the LLM used to write: only the pantry items, which hid what you'd have to buy.
        "ingredients": ["frozen peas", "spinach"],
        "uses": ["Spinach, bagged"],
        **changes,
    }
    return {"meals": [meal], "groceries": []}


def only_dinner_tonight() -> None:
    days = [[] for _ in range(7)]
    days[TODAY.weekday()] = ["dinner"]
    assert client.put("/me/meal-schedule", json={"days": days}).status_code == 200


def test_a_recipe_meal_lists_the_recipes_own_ingredients(monkeypatch):
    recording_llm(monkeypatch, soup_plan())
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [SPLIT_PEA_SOUP])
    only_dinner_tonight()
    add("Frozen peas", 0)
    add("Spinach, bagged", 1)

    meal = client.get("/plan").json()["meals"][0]

    assert meal["ingredients"] == ["Ham", "Split peas", "Onions", "Carrots", "Frozen peas", "Salt"]
    assert meal["have"] == ["Frozen peas", "Salt"]  # salt is a staple every kitchen has
    assert meal["need"] == ["Ham", "Split peas", "Onions", "Carrots"]
    assert meal["steps"] == ["Boil the ham.", "Add the peas."]


def test_uses_chips_for_a_recipe_come_from_the_recipe_not_the_llm(monkeypatch):
    recording_llm(monkeypatch, soup_plan())
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [SPLIT_PEA_SOUP])
    only_dinner_tonight()
    add("Frozen peas", 0)
    add("Spinach, bagged", 1)

    uses = client.get("/plan").json()["meals"][0]["uses"]

    # The LLM said it uses the spinach, but the recipe has no spinach in it.
    assert [u["label"] for u in uses] == ["Frozen peas · Today"]


def test_what_a_recipe_needs_goes_on_the_grocery_list(monkeypatch):
    recording_llm(monkeypatch, soup_plan())
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [SPLIT_PEA_SOUP])
    only_dinner_tonight()
    add("Frozen peas", 0)

    body = client.get("/plan").json()

    assert set(body["extras"]) >= {"Ham", "Split peas", "Onions", "Carrots"}
    assert "Salt" not in body["extras"]
    assert body["critic"].startswith("Checked")  # the list covers the recipe, so it passes


def test_a_recipe_missing_food_is_not_given_out_before_the_shopping_trip(monkeypatch):
    pantry_only = {
        "meals": [
            {"day": 0, "meal": "dinner", "title": "Buttered peas", "ingredients": ["frozen peas"]}
        ],
        "groceries": [],
    }
    prompts = recording_llm(monkeypatch, pantry_only)
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [SPLIT_PEA_SOUP])
    only_dinner_tonight()
    add("Frozen peas", 0)
    trip = (TODAY + timedelta(days=3)).isoformat()
    body = {"shoppingWeekday": None, "shoppingOn": trip, "planWithGroceries": True}
    assert client.put("/me/shopping", json=body).status_code == 200

    plan = client.get("/plan").json()

    # Tonight is before the trip and the soup needs ham, so the LLM plans tonight instead.
    assert len(prompts) == 1
    assert [m["recipeId"] for m in plan["meals"]] == [None]
    assert "Ham" not in plan["extras"]
    assert plan["critic"].startswith("Checked")


def test_a_recipe_the_pantry_covers_is_fine_before_the_trip(monkeypatch):
    prompts = recording_llm(monkeypatch, soup_plan())
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [SPLIT_PEA_SOUP])
    only_dinner_tonight()
    for name in ("Ham", "Split peas", "Onions", "Carrots", "Frozen peas"):
        add(name, 1)
    trip = (TODAY + timedelta(days=3)).isoformat()
    body = {"shoppingWeekday": None, "shoppingOn": trip, "planWithGroceries": True}
    assert client.put("/me/shopping", json=body).status_code == 200

    plan = client.get("/plan").json()

    assert prompts == []  # the recipe filled the only slot
    assert plan["critic"].startswith("Checked")
    assert plan["meals"][0]["need"] == []


def test_the_llm_is_told_which_meals_recipes_already_cover(monkeypatch):
    prompts = recording_llm(monkeypatch, soup_plan(day=1, recipe_id=None))
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [SPLIT_PEA_SOUP])
    days = [[] for _ in range(7)]
    days[TODAY.weekday()] = ["dinner"]
    days[(TODAY + timedelta(days=1)).weekday()] = ["dinner"]
    assert client.put("/me/meal-schedule", json={"days": days}).status_code == 200
    add("Frozen peas", 1)

    client.get("/plan")

    assert "Plan exactly this 1 meal" in prompts[0]  # only tomorrow is left for the LLM
    assert "already planned from recipes" in prompts[0]
    assert "- Tonight · Dinner: Split pea soup" in prompts[0]


def test_a_meal_the_llm_invented_still_uses_its_own_ingredients(monkeypatch):
    plan = soup_plan(recipe_id=None, ingredients=["frozen peas", "spinach"], steps=["Heat."])
    use_fake_llm(monkeypatch, json.dumps(plan))
    only_dinner_tonight()
    add("Frozen peas", 1)
    add("Spinach, bagged", 1)

    meal = client.get("/plan").json()["meals"][0]

    assert meal["ingredients"] == ["frozen peas", "spinach"]
    assert meal["recipeId"] is None


# --- Breakfasts come from TheMealDB's Breakfast category ---

PANCAKES = Recipe(
    id="b1", title="Oatmeal pancakes", ingredients=("eggs", "milk"), category="Breakfast"
)


def test_the_breakfast_category_is_searched_only_when_breakfasts_are_planned(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    calls: list[dict] = []
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: calls.append(kwargs) or [])
    pantry = [{"id": "1", "name": "Eggs", "storage": "fridge", "best_before": None}]
    breakfasts = [["breakfast", "dinner"]] * 7

    graph.run_planner(pantry)
    graph.run_planner(pantry, schedule=breakfasts)

    assert calls[0]["categories"] == []
    assert calls[1]["categories"] == ["Breakfast"]


def test_breakfast_recipes_survive_the_cut_and_the_category_cap():
    mains = [Recipe(id=f"m{n}", title=f"Main {n}", ingredients=("rice",)) for n in range(40)]
    breakfasts = [
        Recipe(id=f"b{n}", title=f"Breakfast {n}", ingredients=("eggs",), category="Breakfast")
        for n in range(8)
    ]

    kept = graph.suitable_recipes([*mains, *breakfasts], [])

    assert len([r for r in kept if r.category == "Breakfast"]) == 8
    assert len([r for r in kept if r.category != "Breakfast"]) == graph.MAX_CANDIDATE_RECIPES


def test_a_breakfast_slot_gets_a_breakfast_recipe(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    stew = Recipe(
        id="s1", title="Chicken stew", ingredients=("chicken thighs",), category="Chicken"
    )
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [stew, PANCAKES])
    days = [[] for _ in range(7)]
    days[(TODAY + timedelta(days=1)).weekday()] = ["breakfast", "dinner"]
    assert client.put("/me/meal-schedule", json={"days": days}).status_code == 200
    add("Eggs", 3)
    add("Milk 2%", 3)
    add("Chicken thighs", 3)

    meals = {m["meal"]: m["recipeId"] for m in client.get("/plan").json()["meals"]}

    assert meals == {"breakfast": "b1", "dinner": "s1"}
    assert prompts == []  # both slots had a recipe


# --- Alternatives when a meal is skipped ---


def test_a_recipe_meal_comes_with_alternatives_for_its_slot(monkeypatch):
    recording_llm(monkeypatch, GOOD_PLAN)
    stews = [
        Recipe(id=f"s{n}", title=f"Stew {n}", ingredients=("chicken thighs", f"herb {n}"))
        for n in range(4)
    ]
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: stews)
    only_dinner_tonight()
    add("Chicken thighs", 1)

    meal = client.get("/plan").json()["meals"][0]

    assert meal["recipeId"] == "s0"
    alternatives = meal["alternatives"]
    assert [a["recipeId"] for a in alternatives] == ["s1", "s2"]
    assert [a["id"] for a in alternatives] == ["meal1-alt1", "meal1-alt2"]
    # Each is a full meal for the same slot, with its own shopping needs and no alternatives.
    assert all(a["when"] == meal["when"] for a in alternatives)
    assert alternatives[0]["need"] == ["Herb 1"]
    assert alternatives[0]["alternatives"] == []


def test_alternatives_are_not_on_the_grocery_list_until_chosen(monkeypatch):
    recording_llm(monkeypatch, GOOD_PLAN)
    stews = [
        Recipe(id=f"s{n}", title=f"Stew {n}", ingredients=("chicken thighs", f"herb {n}"))
        for n in range(3)
    ]
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: stews)
    only_dinner_tonight()
    add("Chicken thighs", 1)

    plan = client.get("/plan").json()

    assert "Herb 0" in plan["extras"]
    assert "Herb 1" not in plan["extras"]


def test_meals_the_llm_invented_have_no_alternatives(monkeypatch):
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    meals = client.get("/plan").json()["meals"]

    assert all(m["alternatives"] == [] for m in meals)


# --- A small top-up before the shopping trip ---


def set_trip(days: int) -> None:
    trip = (TODAY + timedelta(days=days)).isoformat()
    body = {"shoppingWeekday": None, "shoppingOn": trip, "planWithGroceries": True}
    assert client.put("/me/shopping", json=body).status_code == 200


def test_a_recipe_before_the_trip_lists_its_top_up_to_buy_first(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    soup = Recipe(id="9", title="Pea soup", ingredients=("frozen peas", "onion", "stock"))
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [soup])
    only_dinner_tonight()
    add("Frozen peas", 0)
    set_trip(3)

    plan = client.get("/plan").json()

    assert plan["meals"][0]["recipeId"] == "9"
    assert plan["critic"].startswith("Checked")  # the top-up counts for a meal before the trip
    assert prompts == []
    top_ups = [g["name"] for g in plan["groceryList"] if g["beforeTrip"]]
    assert top_ups == ["Onion", "Stock"]
    assert [g["name"] for g in plan["groceryList"]][:2] == ["Onion", "Stock"]  # they come first


def test_with_groceries_off_a_recipe_needs_nothing_missing(monkeypatch):
    pantry_only = {
        "meals": [{"day": 0, "meal": "dinner", "title": "Peas", "ingredients": ["frozen peas"]}],
        "groceries": [],
    }
    recording_llm(monkeypatch, pantry_only)
    soup = Recipe(id="9", title="Pea soup", ingredients=("frozen peas", "onion"))
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [soup])
    only_dinner_tonight()
    add("Frozen peas", 0)
    body = {"shoppingWeekday": None, "shoppingOn": None, "planWithGroceries": False}
    assert client.put("/me/shopping", json=body).status_code == 200

    plan = client.get("/plan").json()

    assert plan["meals"][0]["recipeId"] is None
    assert plan["groceryList"] == []


def test_an_llm_meal_cannot_use_a_top_up_before_the_trip(monkeypatch):
    soup = Recipe(id="9", title="Pea soup", ingredients=("frozen peas", "onion"))
    invented = {
        "meals": [
            {"day": 1, "meal": "dinner", "title": "Onion bhaji", "ingredients": ["onion"]},
        ],
        "groceries": [],
    }
    prompts = recording_llm(monkeypatch, invented)
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [soup])
    days = [[] for _ in range(7)]
    days[TODAY.weekday()] = ["dinner"]
    days[(TODAY + timedelta(days=1)).weekday()] = ["dinner"]
    assert client.put("/me/meal-schedule", json={"days": days}).status_code == 200
    add("Frozen peas", 0)
    set_trip(3)

    plan = client.get("/plan").json()

    # The onion is a top-up for the soup; the LLM's bhaji can't lean on it before the trip.
    assert len(prompts) == graph.MAX_REVISIONS
    assert "before the shopping trip" in plan["critic"]


# --- An alternative for the meals the LLM plans ---


def test_an_llm_meal_carries_its_alternative(monkeypatch):
    reply = {
        "meals": [
            {
                "day": 0,
                "meal": "dinner",
                "title": "Spinach omelette",
                "ingredients": ["spinach", "eggs"],
                "uses": ["Spinach, bagged"],
                "alternative": {
                    "title": "Spinach rice",
                    "ingredients": ["spinach", "rice"],
                    "uses": ["Spinach, bagged"],
                    "steps": ["Cook the rice.", "Stir in the spinach."],
                    "recipe_id": "52772",
                },
            }
        ],
        "groceries": [],
    }
    use_fake_llm(monkeypatch, json.dumps(reply))
    only_dinner_tonight()
    add("Spinach, bagged", 0)
    add("Eggs", 5)
    add("Rice", 30)

    meal = client.get("/plan").json()["meals"][0]

    assert [a["title"] for a in meal["alternatives"]] == ["Spinach rice"]
    alternative = meal["alternatives"][0]
    assert alternative["id"] == "meal1-alt1"
    assert alternative["when"] == meal["when"]
    assert alternative["recipeId"] is None  # the LLM can't attach a recipe
    assert alternative["steps"] == ["Cook the rice.", "Stir in the spinach."]


def test_an_alternative_that_breaks_a_rule_is_dropped_not_retried(monkeypatch):
    reply = {
        "meals": [
            {
                "day": 0,
                "meal": "dinner",
                "title": "Spinach omelette",
                "ingredients": ["spinach", "eggs"],
                "alternative": {"title": "Saffron rice", "ingredients": ["saffron", "rice"]},
            }
        ],
        "groceries": [],
    }
    prompts = recording_llm(monkeypatch, reply)
    only_dinner_tonight()
    add("Spinach, bagged", 0)
    add("Eggs", 5)
    add("Rice", 30)

    plan = client.get("/plan").json()

    # Saffron isn't in the pantry or on the list: the spare goes, the plan itself is fine.
    assert len(prompts) == 1
    assert plan["critic"].startswith("Checked")
    assert plan["meals"][0]["alternatives"] == []


def test_the_llm_is_asked_for_an_alternative(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    add("Spinach, bagged", 1)

    client.get("/plan")

    assert 'Give every meal one "alternative"' in prompts[0]
