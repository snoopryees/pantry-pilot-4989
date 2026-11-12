import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app.agents import graph
from app.main import app
from tests.conftest import sign_in_as

client = TestClient(app)

EMPTY = {"allergies": [], "customAllergies": [], "diets": [], "cuisines": []}


def save(**preferences) -> dict:
    res = client.put("/me/preferences", json={**EMPTY, **preferences})
    assert res.status_code == 200, res.text
    return res.json()


def test_new_user_is_not_onboarded():
    assert client.get("/me").json() == {"onboarded": False, "preferences": EMPTY}


def test_saved_preferences_come_back():
    saved = save(allergies=["peanut", "sesame"], diets=["vegetarian"], cuisines=["thai"])

    assert saved["onboarded"] is True
    assert client.get("/me").json() == saved
    assert saved["preferences"]["allergies"] == ["peanut", "sesame"]


def test_skipping_saves_empty_preferences_and_finishes_onboarding():
    assert save() == {"onboarded": True, "preferences": EMPTY}
    assert client.get("/me").json()["onboarded"] is True


def test_saving_again_replaces_everything():
    save(allergies=["egg"], cuisines=["italian", "mexican"])
    saved = save(cuisines=["korean"])

    assert saved["preferences"] == {**EMPTY, "cuisines": ["korean"]}


def test_custom_allergies_are_tidied():
    saved = save(customAllergies=["  Kiwi ", "kiwi", "Sumac"])

    assert saved["preferences"]["customAllergies"] == ["kiwi", "sumac"]


def test_rejects_unknown_options():
    for body in ({"diets": ["keto?"]}, {"cuisines": ["martian"]}, {"allergies": ["nuts"]}):
        res = client.put("/me/preferences", json={**EMPTY, **body})
        assert res.status_code == 422, body


def test_rejects_blank_or_long_custom_allergies():
    for value in ("   ", "x" * 41):
        res = client.put("/me/preferences", json={**EMPTY, "customAllergies": [value]})
        assert res.status_code == 422, value


def test_users_have_their_own_preferences():
    save(allergies=["fish"])

    sign_in_as("someone-else")

    assert client.get("/me").json() == {"onboarded": False, "preferences": EMPTY}


STIR_FRY_PLAN = {
    "meals": [
        {
            "when": "Tonight · Dinner",
            "title": "Spinach & chicken stir-fry",
            "ingredients": ["spinach", "chicken thigh", "soy sauce"],
            "uses": ["Spinach, bagged", "Chicken thighs"],
        }
    ],
    "extras": ["soy sauce", "oats"],
}


@pytest.fixture(autouse=True)
def stir_fry_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """The planner's LLM always suggests the stir-fry, so these tests check the critic only."""
    fake = FakeListChatModel(responses=[json.dumps(STIR_FRY_PLAN)])
    monkeypatch.setattr(graph, "get_llm", lambda: fake)


def stock_stub_plan_ingredients() -> None:
    # The fake LLM's meal uses spinach, chicken thigh and soy sauce (soy sauce is an extra).
    for name in ("Spinach, bagged", "Chicken thighs"):
        client.post("/pantry", json={"name": name, "storage": "fridge"})


def test_plan_without_preferences_is_checked():
    stock_stub_plan_ingredients()

    assert client.get("/plan").json()["critic"] == (
        "Checked: every ingredient is in your pantry or list."
    )


def test_plan_respects_saved_allergies():
    stock_stub_plan_ingredients()
    save(allergies=["soy"])

    critic = client.get("/plan").json()["critic"]

    assert critic.startswith("Could not confirm")
    assert "contains soy" in critic


def test_plan_respects_saved_diets():
    stock_stub_plan_ingredients()
    save(diets=["vegetarian"])

    assert "doesn't fit vegetarian" in client.get("/plan").json()["critic"]


def test_plan_passes_when_preferences_allow_it():
    stock_stub_plan_ingredients()
    save(allergies=["peanut"], diets=["no pork"], cuisines=["chinese"])

    assert client.get("/plan").json()["critic"] == (
        "Checked: every ingredient is in your pantry or list, "
        "and none match your allergies or diet."
    )
