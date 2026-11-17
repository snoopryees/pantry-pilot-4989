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


def test_recipes_are_offered_in_the_prompt(monkeypatch):
    prompts: list[str] = []

    class RecordingLLM:
        def invoke(self, prompt):
            prompts.append(prompt)
            return AIMessage(content=json.dumps(GOOD_PLAN))

    stir_fry = Recipe(id="2", title="Chicken stir-fry", ingredients=("chicken thighs", "spinach"))
    monkeypatch.setattr(graph, "get_llm", RecordingLLM)
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [stir_fry])
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    client.get("/plan")

    assert "Recipes from TheMealDB" in prompts[0]
    assert "- [2] Chicken stir-fry: chicken thighs, spinach" in prompts[0]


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
CURRY = Recipe(id="12", title="Green curry", ingredients=("chicken", "coconut milk"), area="Thai")


def test_recipes_that_break_an_allergy_never_reach_the_llm(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    monkeypatch.setattr(
        graph, "find_recipes", lambda names, **kwargs: [PAD_THAI, GREEK_SALAD, CURRY]
    )
    pantry = [{"id": "1", "name": "Spinach, bagged", "storage": "fridge", "best_before": None}]

    graph.run_planner(pantry, restrictions=["peanut", "dairy"])

    assert "Pad Thai" not in prompts[0]  # peanuts
    assert "Greek salad" not in prompts[0]  # feta is dairy
    assert "[12] Green curry" in prompts[0]  # coconut milk isn't dairy


def test_recipes_that_break_a_diet_are_dropped():
    kept = graph.suitable_recipes([PAD_THAI, GREEK_SALAD, CURRY], ["vegetarian"])

    assert [r.title for r in kept] == ["Pad Thai", "Greek salad"]


def test_suitable_recipes_keep_the_order_find_recipes_gave():
    kept = graph.suitable_recipes([GREEK_SALAD, PAD_THAI, CURRY], [])

    assert [r.title for r in kept] == ["Greek salad", "Pad Thai", "Green curry"]


def test_meal_built_from_an_offered_recipe_carries_its_photo(monkeypatch):
    curry = Recipe(
        id="12",
        title="Green curry",
        ingredients=("chicken thighs", "spinach"),
        image="https://www.themealdb.com/images/media/meals/curry.jpg",
    )
    plan = {
        "meals": [
            {**GOOD_PLAN["meals"][0], "title": "Green curry", "recipe_id": "12"},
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
    # An id we never offered is dropped, so the meal can't show another dish's photo.
    assert meals[1]["recipeId"] is None
    assert meals[1]["image"] is None


def test_allergies_and_diets_both_remove_recipes():
    satay = Recipe(id="20", title="Chicken satay", ingredients=("chicken", "peanut"), area="Thai")
    larb = Recipe(id="21", title="Pork larb", ingredients=("pork", "lime"), area="Thai")
    tofu = Recipe(id="22", title="Tofu stir-fry", ingredients=("tofu", "rice"), area="Chinese")
    salad = Recipe(id="23", title="Herb salad", ingredients=("lettuce", "mint"), area="Thai")

    kept = graph.suitable_recipes([satay, larb, tofu, salad], restrictions=["peanut", "no pork"])

    # Satay breaks the allergy, larb breaks the diet: both gone, however Thai they are.
    assert [r.title for r in kept] == ["Tofu stir-fry", "Herb salad"]


def test_recipes_are_filtered_before_the_list_is_cut(monkeypatch):
    prompts = recording_llm(monkeypatch, GOOD_PLAN)
    peanutty = [Recipe(id=f"p{n}", title=f"Satay {n}", ingredients=("peanut",)) for n in range(20)]
    fine = Recipe(id="ok", title="Plain rice", ingredients=("rice",))
    limits: list = []

    def fake_find(names, **kwargs):
        limits.append(kwargs.get("limit"))
        return [*peanutty, fine]

    monkeypatch.setattr(graph, "find_recipes", fake_find)
    pantry = [{"id": "1", "name": "Rice", "storage": "pantry", "best_before": None}]

    graph.run_planner(pantry, restrictions=["peanut"])

    # 20 peanut recipes ahead of it don't push the one safe recipe out of the prompt.
    assert limits == [None]
    assert "[ok] Plain rice" in prompts[0]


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
            {**GOOD_PLAN["meals"][0], "recipe_id": "12", "steps": ["LLM's own summary"]},
            {**GOOD_PLAN["meals"][0], "title": "Quick stir-fry", "steps": ["Chop.", "Fry."]},
        ],
        "extras": ["soy sauce"],
    }
    recording_llm(monkeypatch, plan)
    monkeypatch.setattr(graph, "find_recipes", lambda names, **kwargs: [curry])
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    from_recipe, invented = client.get("/plan").json()["meals"]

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
