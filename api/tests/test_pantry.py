from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import ItemLogRow, PantryItemRow
from app.main import app
from app.reseed_demo import EXTRA_ITEMS, reseed
from app.routers.pantry import MAX_BULK_ITEMS
from app.seed import DEMO_ITEMS, reset, seed
from app.services.foodkeeper import estimate_best_before
from tests.conftest import TEST_USER, sign_in_as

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


def test_bulk_add_saves_every_item_and_estimates_missing_dates():
    bought = date(2026, 11, 9)
    res = client.post(
        "/pantry/bulk",
        json=[
            {"name": "Milk", "storage": "fridge", "bestBefore": "2026-11-16", "source": "upc"},
            {"name": "Bananas", "storage": "pantry", "purchasedOn": "2026-11-09", "source": "plu"},
        ],
    )

    assert res.status_code == 201
    milk, bananas = res.json()
    assert milk["bestBefore"] == "2026-11-16"
    assert bananas["source"] == "plu"
    expected = estimate_best_before(bought, "pantry", name="Bananas")
    assert bananas["bestBefore"] == expected.isoformat()
    assert sorted(names()) == ["Bananas", "Milk"]


def test_bulk_add_saves_nothing_when_one_item_is_invalid():
    res = client.post(
        "/pantry/bulk",
        json=[{"name": "Milk", "storage": "fridge"}, {"name": "Rocks", "storage": "garage"}],
    )

    assert res.status_code == 422
    assert names() == []


@pytest.mark.parametrize("count", [0, MAX_BULK_ITEMS + 1])
def test_bulk_add_rejects_empty_and_oversized_lists(count):
    body = [{"name": "Milk", "storage": "fridge"}] * count
    assert client.post("/pantry/bulk", json=body).status_code == 422


def test_bulk_added_items_belong_to_the_signed_in_user():
    client.post("/pantry/bulk", json=[{"name": "Milk", "storage": "fridge"}])

    sign_in_as("someone-else")
    assert names() == []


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
    ("outcome", "still_listed"),
    [("used", False), ("tossed", False), ("kept", True), ("still_good", True)],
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


def test_still_good_moves_best_before_to_tomorrow():
    item = add(bestBefore=str(date.today() - timedelta(days=2)))

    res = client.post(f"/pantry/{item['id']}/log", json={"outcome": "still_good"})

    assert res.status_code == 200
    tomorrow = str(date.today() + timedelta(days=1))
    assert res.json()["bestBefore"] == tomorrow
    assert client.get("/pantry").json()[0]["bestBefore"] == tomorrow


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


def in_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def freeze_then_thaw(**overrides) -> dict:
    item = add(name="Chicken thighs", **overrides)
    client.post(f"/pantry/{item['id']}/freeze")
    return client.post(f"/pantry/{item['id']}/thaw").json()


def test_thawed_item_can_be_refrozen():
    thawed = freeze_then_thaw()
    assert thawed["thawed"] is True
    assert thawed["freezerDays"] == 270

    res = client.post(f"/pantry/{thawed['id']}/freeze")

    assert res.status_code == 200
    assert res.json()["storage"] == "freezer"
    assert res.json()["bestBefore"] == in_days(270)


def test_refreezing_pauses_the_after_thawing_clock_instead_of_restarting_it():
    thawed = freeze_then_thaw()
    # A day later: the chicken is due today, so it has no fridge days left.
    client.patch(f"/pantry/{thawed['id']}", json={"bestBefore": in_days(0)})

    client.post(f"/pantry/{thawed['id']}/freeze")
    again = client.post(f"/pantry/{thawed['id']}/thaw").json()

    assert again["bestBefore"] == in_days(0)  # not another full day


def test_refreezing_keeps_the_freezer_time_from_the_first_freeze(session_factory):
    thawed = freeze_then_thaw()
    with session_factory() as session:
        session.get(PantryItemRow, thawed["id"]).frozen_on = date.today() - timedelta(days=100)
        session.commit()

    assert client.get("/pantry").json()[0]["freezerDays"] == 170
    assert client.post(f"/pantry/{thawed['id']}/freeze").json()["bestBefore"] == in_days(170)


def test_item_added_to_the_freezer_counts_its_freezer_time_from_purchase():
    item = add(name="Chicken thighs", storage="freezer", purchasedOn=in_days(-200))

    thawed = client.post(f"/pantry/{item['id']}/thaw").json()

    assert thawed["freezerDays"] == 70


@pytest.mark.parametrize(
    "case",
    ["past its after-thawing date", "out of freezer time"],
)
def test_thawed_item_cannot_be_refrozen_when(case, session_factory):
    thawed = freeze_then_thaw()
    if case == "past its after-thawing date":
        client.patch(f"/pantry/{thawed['id']}", json={"bestBefore": in_days(-1)})
    else:
        with session_factory() as session:
            row = session.get(PantryItemRow, thawed["id"])
            row.frozen_on = date.today() - timedelta(days=270)
            session.commit()

    assert client.get("/pantry").json()[0]["freezerDays"] is None
    assert client.post(f"/pantry/{thawed['id']}/freeze").status_code == 409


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


def test_seed_notes_are_dated_from_today(session_factory):
    # A fixed "bought Oct 18" on spinach with 1 day left looked wrong in a November demo.
    with session_factory() as session:
        seed(session, TEST_USER)
    spinach = client.get("/pantry").json()[0]
    four_days_ago = date.today() - timedelta(days=4)
    assert spinach["note"] == f"bought {four_days_ago:%b} {four_days_ago.day}"


# --- Amounts (quantity + unit) ---


def test_items_start_with_no_amount():
    item = add()

    assert (item["quantity"], item["unit"]) == (None, None)


def test_add_with_an_amount():
    item = add(name="Rice", storage="pantry", quantity=2000, unit="g")

    assert (item["quantity"], item["unit"]) == (2000, "g")
    assert client.get("/pantry").json()[0]["quantity"] == 2000


def test_patch_changes_the_amount_and_date():
    item = add(name="Apples", quantity=6, unit="count")
    new_date = str(date.today() + timedelta(days=3))

    res = client.patch(
        f"/pantry/{item['id']}", json={"quantity": 4, "unit": "count", "bestBefore": new_date}
    )

    assert res.status_code == 200
    assert (res.json()["quantity"], res.json()["unit"], res.json()["bestBefore"]) == (
        4,
        "count",
        new_date,
    )


def test_patch_can_stop_tracking_the_amount():
    item = add(name="Milk", quantity=1000, unit="ml")

    res = client.patch(f"/pantry/{item['id']}", json={"quantity": None, "unit": None})

    assert (res.json()["quantity"], res.json()["unit"]) == (None, None)


def test_amount_needs_a_known_unit_and_cant_be_negative():
    item = add()
    bad = [
        {"quantity": 5},  # no unit
        {"unit": "g"},  # no quantity
        {"quantity": 5, "unit": None},
        {"quantity": -1, "unit": "g"},
        {"quantity": 5, "unit": "cups"},
    ]
    for body in bad:
        assert client.patch(f"/pantry/{item['id']}", json=body).status_code == 422, body
        assert (
            client.post("/pantry", json={"name": "X", "storage": "fridge", **body}).status_code
            == 422
        ), body


def test_reset_empties_a_pantry_so_the_demo_can_start_again(session_factory):
    add(name="Potato chips")
    with session_factory() as session:
        assert reset(session, TEST_USER) == 1
        assert seed(session, TEST_USER) == len(DEMO_ITEMS)
    assert "Potato chips" not in names()
    assert len(names()) == len(DEMO_ITEMS)


def test_reseed_demo_gives_the_presentation_pantry_and_preferences(session_factory):
    add(name="Potato chips")
    with session_factory() as session:
        assert reseed(session, TEST_USER) == (1, len(DEMO_ITEMS) + len(EXTRA_ITEMS))
        # Running it again replaces the pantry instead of adding a second copy.
        assert reseed(session, TEST_USER) == (23, 23)

    pantry = client.get("/pantry").json()
    assert len(pantry) == 23
    assert "Potato chips" not in names()
    assert pantry[0]["name"] == "Chicken drumsticks"
    assert pantry[0]["bestBefore"] == (date.today() + timedelta(days=1)).isoformat()
    me = client.get("/me").json()
    assert me["onboarded"] is True
    assert me["preferences"]["allergies"] == ["peanut"]
