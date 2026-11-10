import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import ItemLogRow
from app.main import app
from app.seed import DEMO_ITEMS, seed

client = TestClient(app)


def add(**overrides) -> dict:
    res = client.post("/pantry", json={"name": "Milk", "storage": "fridge", **overrides})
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
    assert res.json() == {**item, "storage": "freezer"}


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


def test_seed_fills_an_empty_pantry_once(session_factory):
    with session_factory() as session:
        assert seed(session) == len(DEMO_ITEMS)
        assert seed(session) == 0

    assert len(names()) == len(DEMO_ITEMS)
    assert names()[0] == "Spinach, bagged"
