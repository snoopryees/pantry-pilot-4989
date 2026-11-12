from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import ItemLogRow
from app.main import app
from app.seed import DEMO_ITEMS, seed
from tests.conftest import TEST_USER

client = TestClient(app)


def add(**overrides) -> dict:
    body = {"name": "Milk", "storage": "fridge", **overrides}
    res = client.post("/pantry", json=body)
    assert res.status_code == 201
    return res.json()


def names() -> list[str]:
    return [item["name"] for item in client.get("/pantry").json()]


def test_pantry_starts_empty():
    assert client.get("/pantry").json() == []


def test_add_then_list_uses_camel_case():
    created = add(bestBefore="2026-11-20", purchasedOn="2026-11-09", upc="0055872004004")

    assert created["id"]
    assert created["bestBefore"] == "2026-11-20"
    assert created["purchasedOn"] == "2026-11-09"
    assert created["source"] == "manual"
    assert "best_before" not in created
    assert client.get("/pantry").json() == [created]


def test_list_sorts_soonest_first_with_unknown_dates_last():
    add(name="Unknown date")
    add(name="Later", bestBefore="2026-12-01")
    add(name="Soon", bestBefore="2026-11-10")

    assert names() == ["Soon", "Later", "Unknown date"]


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Milk", "storage": "garage"},
        {"name": "   ", "storage": "fridge"},
        {"storage": "fridge"},
        {"name": "Milk", "storage": "fridge", "source": "guess"},
    ],
)
def test_add_rejects_invalid_items(body):
    assert client.post("/pantry", json=body).status_code == 422


def test_patch_only_changes_fields_sent():
    item = add(note="opened", bestBefore="2026-11-20")

    res = client.patch(f"/pantry/{item['id']}", json={"storage": "freezer"})

    assert res.status_code == 200
    assert res.json() == {**item, "storage": "freezer", "freezerDays": None}


def test_patch_can_clear_an_optional_field():
    item = add(bestBefore="2026-11-20")

    res = client.patch(f"/pantry/{item['id']}", json={"bestBefore": None})

    assert res.status_code == 200
    assert res.json()["bestBefore"] is None


@pytest.mark.parametrize("field", ["name", "storage", "note", "source"])
def test_patch_rejects_null_for_required_fields(field):
    item = add()

    assert client.patch(f"/pantry/{item['id']}", json={field: None}).status_code == 422


def test_patch_unknown_item_is_404():
    assert client.patch("/pantry/nope", json={"note": "x"}).status_code == 404


@pytest.mark.parametrize(
    ("outcome", "still_listed"), [("used", False), ("tossed", False), ("kept", True)]
)
def test_log_outcome(outcome, still_listed, session_factory):
    item = add()

    res = client.post(f"/pantry/{item['id']}/log", json={"outcome": outcome})

    assert res.status_code == 200
    assert (names() == ["Milk"]) is still_listed
    with session_factory() as session:
        log = session.scalars(select(ItemLogRow)).one()
    assert (log.item_id, log.outcome) == (item["id"], outcome)


def test_log_on_removed_item_is_409():
    item = add()
    client.post(f"/pantry/{item['id']}/log", json={"outcome": "tossed"})

    res = client.post(f"/pantry/{item['id']}/log", json={"outcome": "used"})

    assert res.status_code == 409


def test_kept_item_can_be_logged_again():
    item = add()
    client.post(f"/pantry/{item['id']}/log", json={"outcome": "kept"})

    res = client.post(f"/pantry/{item['id']}/log", json={"outcome": "used"})

    assert res.status_code == 200
    assert names() == []


def test_log_unknown_item_is_404():
    assert client.post("/pantry/nope/log", json={"outcome": "used"}).status_code == 404


def test_log_rejects_unknown_outcome():
    item = add()

    assert client.post(f"/pantry/{item['id']}/log", json={"outcome": "eaten"}).status_code == 422


def test_list_says_how_long_freezing_would_keep_an_item():
    add(name="Chicken thighs")

    assert client.get("/pantry").json()[0]["freezerDays"] == 270


def test_freeze_moves_item_and_resets_best_before():
    item = add(name="Chicken thighs", bestBefore="2026-11-10")

    res = client.post(f"/pantry/{item['id']}/freeze")

    assert res.status_code == 200
    body = res.json()
    assert body["storage"] == "freezer"
    assert body["bestBefore"] == (date.today() + timedelta(days=270)).isoformat()
    assert body["freezerDays"] is None


def test_thaw_moves_item_back_and_resets_best_before():
    item = add(name="Chicken thighs", storage="freezer")

    res = client.post(f"/pantry/{item['id']}/thaw")

    assert res.status_code == 200
    body = res.json()
    assert body["storage"] == "fridge"
    assert body["bestBefore"] == (date.today() + timedelta(days=1)).isoformat()


def test_thawed_item_cannot_be_frozen_again():
    item = add(name="Chicken thighs", storage="freezer")

    thawed = client.post(f"/pantry/{item['id']}/thaw").json()

    assert thawed["freezerDays"] is None
    assert client.post(f"/pantry/{item['id']}/freeze").status_code == 409


@pytest.mark.parametrize(
    ("name", "storage", "action"),
    [
        ("Large White Eggs", "fridge", "freeze"),  # FoodKeeper doesn't recommend it
        ("Chicken thighs", "freezer", "freeze"),  # already frozen
        ("Chicken thighs", "fridge", "thaw"),  # not frozen
    ],
)
def test_freeze_and_thaw_reject_items_they_do_not_apply_to(name, storage, action):
    item = add(name=name, storage=storage)

    assert client.post(f"/pantry/{item['id']}/{action}").status_code == 409


@pytest.mark.parametrize("action", ["freeze", "thaw"])
def test_freeze_and_thaw_unknown_item_is_404(action):
    assert client.post(f"/pantry/nope/{action}").status_code == 404


def test_freeze_on_removed_item_is_409():
    item = add(name="Chicken thighs")
    client.post(f"/pantry/{item['id']}/log", json={"outcome": "used"})

    assert client.post(f"/pantry/{item['id']}/freeze").status_code == 409


def test_seed_fills_an_empty_pantry_once(session_factory):
    with session_factory() as session:
        assert seed(session, TEST_USER) == len(DEMO_ITEMS)
        assert seed(session, TEST_USER) == 0

    assert len(names()) == len(DEMO_ITEMS)
    assert names()[0] == "Spinach, bagged"
