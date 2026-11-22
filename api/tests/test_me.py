import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app.agents import graph
from app.main import app
from app.routers.me import MAX_MEMBERS
from tests.conftest import sign_in_as

client = TestClient(app)

EMPTY = {"allergies": [], "customAllergies": [], "diets": [], "cuisines": []}


def save(**preferences) -> dict:
    res = client.put("/me/preferences", json={**EMPTY, **preferences})
    assert res.status_code == 200, res.text
    return res.json()


def test_new_user_is_not_onboarded():
    assert client.get("/me").json() == {"onboarded": False, "preferences": EMPTY, "members": []}


def test_saved_preferences_come_back():
    saved = save(allergies=["peanut", "sesame"], diets=["vegetarian"], cuisines=["thai"])

    assert saved["onboarded"] is True
    assert client.get("/me").json() == saved
    assert saved["preferences"]["allergies"] == ["peanut", "sesame"]


def test_skipping_saves_empty_preferences_and_finishes_onboarding():
    assert save() == {"onboarded": True, "preferences": EMPTY, "members": []}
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

    assert client.get("/me").json() == {"onboarded": False, "preferences": EMPTY, "members": []}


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


# --- Household members ---------------------------------------------------------------------


def add_member(name="Sam", **preferences) -> dict:
    res = client.post("/me/members", json={**EMPTY, "name": name, **preferences})
    assert res.status_code == 201, res.text
    return res.json()


def test_members_are_listed_on_me_in_the_order_added():
    save()
    sam = add_member("Sam", allergies=["peanut"])
    ava = add_member("  Ava ", diets=["vegan"], cuisines=["thai"])

    me = client.get("/me").json()

    assert [m["name"] for m in me["members"]] == ["Sam", "Ava"]
    assert me["members"][0] == {**EMPTY, "allergies": ["peanut"], "name": "Sam", "id": sam["id"]}
    assert me["members"][1]["id"] == ava["id"]
    assert me["preferences"] == EMPTY


def test_update_member_replaces_everything():
    sam = add_member("Sam", allergies=["egg"], cuisines=["italian"])

    res = client.put(
        f"/me/members/{sam['id']}", json={**EMPTY, "name": "Samuel", "diets": ["halal"]}
    )

    assert res.status_code == 200
    assert res.json() == {**EMPTY, "name": "Samuel", "diets": ["halal"], "id": sam["id"]}
    assert client.get("/me").json()["members"] == [res.json()]


def test_remove_member():
    sam = add_member()

    assert client.delete(f"/me/members/{sam['id']}").status_code == 204
    assert client.get("/me").json()["members"] == []
    assert client.delete(f"/me/members/{sam['id']}").status_code == 404


def test_member_needs_a_name_and_known_options():
    for body in ({"name": "   "}, {"name": "x" * 41}, {"name": "Sam", "diets": ["keto?"]}):
        assert client.post("/me/members", json={**EMPTY, **body}).status_code == 422, body


def test_household_size_is_capped():
    for i in range(MAX_MEMBERS):
        add_member(f"Person {i}")

    res = client.post("/me/members", json={**EMPTY, "name": "One more"})

    assert res.status_code == 422
    assert len(client.get("/me").json()["members"]) == MAX_MEMBERS


def test_members_belong_to_their_account():
    sam = add_member()

    sign_in_as("someone-else")

    assert client.get("/me").json()["members"] == []
    for res in (
        client.put(f"/me/members/{sam['id']}", json={**EMPTY, "name": "Mine now"}),
        client.delete(f"/me/members/{sam['id']}"),
    ):
        assert res.status_code == 404


def test_plan_keeps_to_a_members_allergy():
    stock_stub_plan_ingredients()
    save(allergies=["peanut"])
    add_member("Sam", allergies=["soy"])

    critic = client.get("/plan").json()["critic"]

    assert critic.startswith("Could not confirm")
    assert "contains soy" in critic


def test_plan_keeps_to_a_members_diet():
    stock_stub_plan_ingredients()
    add_member("Ava", diets=["vegetarian"])

    assert "doesn't fit vegetarian" in client.get("/plan").json()["critic"]


def test_removed_members_rules_no_longer_apply():
    stock_stub_plan_ingredients()
    sam = add_member("Sam", allergies=["soy"])
    client.delete(f"/me/members/{sam['id']}")

    assert client.get("/plan").json()["critic"].startswith("Checked")


def test_household_preferences_combine_everyone(session_factory):
    from app.routers.me import load_household_preferences
    from tests.conftest import TEST_USER

    save(allergies=["peanut"], cuisines=["thai"])
    add_member("Sam", allergies=["peanut", "egg"], customAllergies=["kiwi"])
    add_member("Ava", diets=["vegan"], cuisines=["thai", "korean"])

    with session_factory() as session:
        combined = load_household_preferences(session, TEST_USER)

    assert combined.allergies == ["peanut", "egg"]
    assert combined.custom_allergies == ["kiwi"]
    assert combined.diets == ["vegan"]
    assert combined.cuisines == ["thai", "korean"]


# --- Allergies and diets are hard rules: what breaks one is never shown ---


def test_a_meal_that_breaks_an_allergy_is_left_out_not_shown():
    stock_stub_plan_ingredients()
    save(allergies=["soy"])

    plan = client.get("/plan").json()

    # The stir-fry has soy sauce, and the LLM kept suggesting it, so it's taken out.
    assert plan["meals"] == []
    assert plan["summary"] == "No meals fit everyone's allergies and diet this time. Try again."
    assert "Left out 1 meal" in plan["critic"]
    assert "soy sauce" not in plan["extras"]


def test_a_members_diet_also_takes_a_meal_out():
    stock_stub_plan_ingredients()
    add_member("Ava", diets=["vegetarian"])

    plan = client.get("/plan").json()

    assert plan["meals"] == []  # chicken
    assert "doesn't fit vegetarian" in plan["critic"]


def test_a_grocery_that_breaks_an_allergy_is_dropped_but_the_meal_stays(monkeypatch):
    reply = {
        "meals": [
            {
                "when": "Tonight · Dinner",
                "title": "Spinach & chicken stir-fry",
                "ingredients": ["spinach", "chicken thigh"],
                "uses": ["Spinach, bagged", "Chicken thighs"],
            }
        ],
        "extras": ["peanut butter", "oats"],
    }
    fake = FakeListChatModel(responses=[json.dumps(reply)])
    monkeypatch.setattr(graph, "get_llm", lambda: fake)
    stock_stub_plan_ingredients()
    save(allergies=["peanut"])

    plan = client.get("/plan").json()

    assert [m["title"] for m in plan["meals"]] == ["Spinach & chicken stir-fry"]
    assert "peanut butter" not in plan["extras"]
    assert "oats" in plan["extras"]
    assert "peanut butter from the grocery list" in plan["critic"]
