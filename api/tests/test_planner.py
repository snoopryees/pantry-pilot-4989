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
        {"label": "Spinach · 1 day", "variant": "urgent"},
        {"label": "Chicken thighs · 4 days", "variant": "soon"},
    ]


def test_chips_say_today_and_past_date_like_the_web_app(monkeypatch):
    plan = {**GOOD_PLAN, "meals": [{**GOOD_PLAN["meals"][0], "uses": ["Spinach, bagged", "Milk"]}]}
    use_fake_llm(monkeypatch, json.dumps(plan))
    add("Spinach, bagged", 0)
    add("Milk", -2)

    uses = client.get("/plan").json()["meals"][0]["uses"]

    assert [u["label"] for u in uses] == ["Spinach · Today", "Milk · Past date"]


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
    monkeypatch.setattr(graph, "find_recipes", lambda names: [stir_fry])
    add("Spinach, bagged", 1)
    add("Chicken thighs", 2)

    client.get("/plan")

    assert "Recipe ideas from TheMealDB" in prompts[0]
    assert "- Chicken stir-fry: chicken thighs, spinach" in prompts[0]


def test_recipes_are_searched_soonest_expiring_first(monkeypatch):
    searched: list[list[str]] = []
    use_fake_llm(monkeypatch, json.dumps(GOOD_PLAN))
    monkeypatch.setattr(graph, "find_recipes", lambda names: searched.append(names) or [])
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
