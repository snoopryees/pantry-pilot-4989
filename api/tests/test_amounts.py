"""Amounts read from what's known about an item, and the backfill for items added without one."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import backfill_amounts
from app.db import PantryItemRow, ProductLookupRow
from app.main import app
from app.services.amounts import amount_from_haul_note, amount_from_name
from app.services.name_decode import DecodedName
from tests.conftest import TEST_USER

client = TestClient(app)


@pytest.mark.parametrize(
    ("name", "amount"),
    [
        ("Large eggs, 12", (12, "count")),
        ("Milk 2%, 4 L", (4000, "ml")),
        ("Greek yogurt 750g", (750, "g")),
        ("Natural spring water 24 pack", (24, "count")),
        ("Eggs, dozen", (12, "count")),
        ("2% milk", None),  # a percentage, not an amount
        ("100% Whole Wheat Bread", None),
        ("7Up", None),
        ("Spaghetti", None),
    ],
)
def test_reads_an_amount_from_a_name(name, amount):
    assert amount_from_name(name) == amount


def test_reads_a_loose_items_count_from_its_note():
    assert amount_from_haul_note("3 from haul photo") == (3, "count")
    assert amount_from_haul_note("from haul photo") == (1, "count")
    assert amount_from_haul_note("bought Nov 16") is None


def test_a_new_item_without_an_amount_takes_the_one_in_its_name():
    res = client.post("/pantry", json={"name": "Large eggs, 12", "storage": "fridge"})
    assert (res.json()["quantity"], res.json()["unit"]) == (12, "count")


def test_an_amount_sent_with_the_item_wins_over_its_name():
    res = client.post(
        "/pantry",
        json={"name": "Large eggs, 12", "storage": "fridge", "quantity": 6, "unit": "count"},
    )
    assert (res.json()["quantity"], res.json()["unit"]) == (6, "count")


def _item(name: str, **extra) -> PantryItemRow:
    return PantryItemRow(
        user_id=extra.pop("user_id", TEST_USER),
        name=name,
        storage="pantry",
        best_before=date(2026, 12, 1),
        **extra,
    )


def test_backfill_fills_only_missing_amounts_from_the_best_source(session_factory):
    calls: list[list[str]] = []

    async def decode(names):
        calls.append(names)
        return [
            DecodedName(name="chips", storage="pantry", food=True, amount=(235, "g"))
            if n == "BBQ chips"
            else None
            for n in names
        ]

    with session_factory() as session:
        session.add(ProductLookupRow(barcode="0062000000001", product={"quantity": "540 mL"}))
        session.add_all(
            [
                _item("Large eggs, 12", source="upc"),
                _item("Chicken soup", source="upc", upc="0062000000001"),
                _item("Pears", source="detector", note="3 from haul photo"),
                _item("BBQ chips", source="upc"),
                _item("Mystery item", source="upc"),
                _item("Rice", source="upc", quantity=500, unit="g"),  # already tracked
                _item("Old eggs, 12", source="upc", removed_at=date(2026, 11, 1)),  # used up
                _item("Their eggs, 12", source="upc", user_id="someone-else"),
            ]
        )
        session.commit()

        fills = backfill_amounts.plan(session, TEST_USER, decode)
        assert {f.item.name: (f.amount, f.source) for f in fills} == {
            "Large eggs, 12": ((12, "count"), "name"),
            "Chicken soup": ((540, "ml"), "Open Food Facts"),
            "Pears": ((3, "count"), "haul photo"),
            "BBQ chips": ((235, "g"), "usual amount"),
        }
        # Only names nothing else could place go to the LLM, in one call.
        assert calls == [["BBQ chips", "Mystery item"]]

        backfill_amounts.apply(session, fills)
        amounts = {i.name: (i.quantity, i.unit) for i in session.query(PantryItemRow)}
        assert amounts["Large eggs, 12"] == (12, "count")
        assert amounts["Rice"] == (500, "g")
        assert amounts["Mystery item"] == (None, None)
        assert amounts["Their eggs, 12"] == (None, None)  # another pantry, not asked for
