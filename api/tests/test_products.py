"""GET /products/{code}: a scanned barcode -> the add-one-item form, with Open Food Facts faked."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import receipt_pipeline
from app.services.products import guess_storage, scanned_barcode

from .conftest import sign_out

client = TestClient(app)

MILK = "0068700122002"  # UPC-A 068700122002, padded like the receipt pipeline does
PRODUCTS = {
    MILK: {
        "product_name": "3.25% homogenized milk",
        "brands": "Dairyland, Saputo",
        "quantity": "2 L",
        "categories_tags": ["en:dairies", "en:milks"],
    },
    "4006381333931": {"product_name": "frozen peas", "categories_tags": ["en:frozen-foods"]},
}


@pytest.fixture
def looked_up(monkeypatch) -> list[str]:
    """Fake Open Food Facts; returns the barcodes it was asked about."""
    calls: list[str] = []

    async def lookup(upc, client=None):
        calls.append(upc)
        return PRODUCTS.get(upc)

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    return calls


def test_a_known_barcode_fills_in_the_form(looked_up):
    res = client.get("/products/068700122002")  # UPC-A as the camera reads it
    assert res.status_code == 200
    body = res.json()
    today = date.today()
    assert looked_up == [MILK]
    assert body["code"] == MILK
    assert body["found"] is True
    assert body["name"] == "3.25% homogenized milk"
    assert body["brand"] == "Dairyland"
    assert (body["quantity"], body["unit"]) == (2000, "ml")
    assert body["storage"] == "fridge"
    assert body["bestBefore"] == body["estimates"]["fridge"]
    assert date.fromisoformat(body["bestBefore"]) > today
    # The freezer keeps it longest; each storage has its own date for the form to switch to.
    assert body["estimates"]["freezer"] > body["estimates"]["fridge"]


def test_frozen_food_goes_in_the_freezer(looked_up):
    body = client.get("/products/4006381333931").json()
    assert body["storage"] == "freezer"
    assert body["name"] == "Frozen peas"


def test_an_unknown_barcode_lets_the_user_type_the_name(looked_up):
    res = client.get("/products/5000112637922")
    assert res.status_code == 200
    body = res.json()
    assert body["found"] is False
    assert body["name"] == ""
    assert body["storage"] == "pantry"
    assert body["bestBefore"] == body["estimates"]["pantry"]


def test_open_food_facts_not_answering_says_so(monkeypatch):
    calls: list[str] = []

    async def down(upc, client=None):
        calls.append(upc)
        raise TimeoutError

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", down)
    body = client.get("/products/5000112637922").json()
    assert body["found"] is False
    assert body["unavailable"] is True  # not "not found": the app offers Try again
    assert len(calls) == 2  # tried twice


def test_a_failed_first_try_is_tried_again(monkeypatch):
    calls: list[str] = []

    async def flaky(upc, client=None):
        calls.append(upc)
        if len(calls) == 1:
            raise ValueError("Expecting value")  # an HTML error page instead of JSON
        return PRODUCTS.get(upc)

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", flaky)
    body = client.get("/products/068700122002").json()
    assert body["found"] is True
    assert body["unavailable"] is False
    assert body["name"] == "3.25% homogenized milk"


def test_an_unknown_product_is_not_unavailable(looked_up):
    body = client.get("/products/5000112637922").json()
    assert (body["found"], body["unavailable"]) == (False, False)


def test_a_product_named_only_in_english_or_french_is_found(monkeypatch):
    async def lookup(upc, client=None):
        return {"product_name": "", "product_name_fr": "Eau de source naturelle"}

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    body = client.get("/products/5000112637922").json()
    assert body["found"] is True
    assert body["name"] == "Eau de source naturelle"


def test_answers_are_kept_in_the_database(looked_up):
    client.get("/products/068700122002")
    client.get("/products/0068700122002")  # the same product as an EAN-13
    assert looked_up == [MILK]


@pytest.mark.parametrize("code", ["12345", "068700122003", "abcdefghijkl", "1" * 20])
def test_a_code_that_isnt_a_barcode_is_refused(looked_up, code):
    res = client.get(f"/products/{code}")
    assert res.status_code == 422
    assert looked_up == []


def test_needs_a_login(looked_up):
    sign_out()
    assert client.get("/products/068700122002").status_code in (401, 503)


@pytest.mark.parametrize(
    ("code", "barcode"),
    [
        ("068700122002", "0068700122002"),  # UPC-A
        ("4006381333931", "4006381333931"),  # EAN-13
        ("96385074", "96385074"),  # EAN-8
        ("04006381333931", "4006381333931"),  # GTIN-14 of one item
        ("4006381333932", None),  # wrong check digit
        ("14006381333938", None),  # GTIN-14 of a case, not one item
    ],
)
def test_scanned_barcode(code, barcode):
    assert scanned_barcode(code) == barcode


def test_guess_storage_by_category_and_foodkeeper():
    assert guess_storage("Milk chocolate bar", ["en:milk-chocolates"]) == "pantry"
    assert guess_storage("Greek yogurt", ["en:yogurts"]) == "fridge"
    assert guess_storage("Chickpeas", ["en:canned-chickpeas"]) == "pantry"


def test_best_before_is_counted_from_today(looked_up):
    body = client.get("/products/068700122002").json()
    days = date.fromisoformat(body["bestBefore"]) - date.today()
    assert timedelta(days=1) <= days <= timedelta(days=30)
