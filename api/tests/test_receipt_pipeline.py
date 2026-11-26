"""Receipt lines -> pantry items, with Open Food Facts and the name decoder faked."""

import asyncio
from datetime import date

import pytest

from app.services import receipt_pipeline
from app.services.name_decode import DecodedName
from app.services.receipt_codes import parse_receipt_code
from app.services.receipt_pipeline import build_receipt
from app.services.receipt_reader import ReadLine, split_line

TODAY = date(2026, 11, 18)

MILK = parse_receipt_code("068700122000", "walmart_ca").value  # check digit rebuilt


# Open Food Facts, keyed by printed code (the pipeline looks up the rebuilt barcode).
PRODUCTS = {
    parse_receipt_code(printed, "walmart_ca").value: product
    for printed, product in {
        "068700122000": {"product_name": "3.25% homogenized milk", "categories_tags": ["en:milks"]},
        "627735266060": {"product_name": "100% Whole Wheat Bread"},
        "627735999990": {"product_name": "Chicken thighs"},
    }.items()
}


@pytest.fixture
def asked(monkeypatch) -> list[list[str]]:
    """Fake Open Food Facts and the decoder; returns the names each decode call was given."""
    calls: list[list[str]] = []

    def food(name: str, storage: str = "pantry", amount=None) -> DecodedName:
        return DecodedName(name=name, storage=storage, food=True, amount=amount)

    plain = {
        "DL HOMO MILK — 3.25% homogenized milk": food("homogenized milk", "fridge"),
        "GV WHEAT BRD — 100% Whole Wheat Bread": food("whole wheat bread"),
        "GV WHEAT BRD — Whole Wheat Bread": food("whole wheat bread", amount=(600, "g")),
        "POTATO RUSSE": food("russet potatoes", amount=(2270, "g")),
        "CANTALOUPE": food("cantaloupe", "fridge", amount=(1, "count")),
        "CHKN THIGHS — Chicken thighs": food("chicken thighs", "fridge"),
        "VIENNA SAUS": food("vienna sausages"),
        "BANANAS": food("bananas"),
        "GV MUG": DecodedName(name="mug", storage="pantry", food=False),
    }

    async def lookup(upc, client=None):
        return PRODUCTS.get(upc)

    async def decode(names):
        calls.append(names)
        return [plain.get(name) for name in names]

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    monkeypatch.setattr(receipt_pipeline, "decode_names", decode)
    return calls


def build(lines: list[ReadLine]):
    return asyncio.run(build_receipt(lines, TODAY))


def by_name(receipt) -> dict:
    return {line.name: line for line in receipt.needs_review + receipt.matched}


def test_split_line_takes_the_last_code():
    assert split_line("TOMATO 057836021900", "1.47") == ReadLine("TOMATO", "057836021900", "1.47")
    assert split_line("BANANAS", "0.26") == ReadLine("BANANAS", "", "0.26")


def test_the_printed_item_count_is_passed_on(asked):
    lines = [ReadLine("DL HOMO MILK", "068700122000", "3.04")]
    receipt = asyncio.run(build_receipt(lines, TODAY, items_printed=3))
    assert (receipt.items_read, receipt.items_printed) == (1, 3)
    assert receipt.model_dump(by_alias=True)["itemsPrinted"] == 3


def test_a_walmart_receipt_becomes_pantry_items(asked):
    receipt = build(
        [
            ReadLine("DL HOMO MILK", "068700122000", "3.04"),
            ReadLine("GV WHEAT BRD", "627735266060", "2.48"),
            ReadLine("BANANAS", "000000040110", "0.26"),
            ReadLine("VIENNA SAUS", "063100006190", "1.47"),
            ReadLine("BC DEPOSIT", "400317500350", "0.10"),
            ReadLine("GV MUG", "628915000010", "4.97"),
        ]
    )
    items = by_name(receipt)
    assert receipt.store == "Walmart" and receipt.purchased_on == TODAY and not receipt.sample
    assert receipt.items_read == 5  # the deposit isn't an item
    assert receipt.items_printed is None  # no count read
    assert "Mug" not in items  # not food

    milk = items["Homogenized milk"]
    assert (milk.storage, milk.upc, milk.source) == ("fridge", MILK, "upc")
    assert milk in receipt.matched or milk.review == "date"
    assert items["Whole wheat bread"] in receipt.matched
    assert items["Bananas"].source == "plu"
    # Not on Open Food Facts: the decoded name is a guess, so the user checks it.
    sausages = items["Vienna sausages"]
    assert sausages.review == "name" and "VIENNA SAUS" in sausages.note
    for line in receipt.needs_review + receipt.matched:
        assert line.best_before is not None
    # One decode call for the whole receipt: the receipt's name, plus the product's when known.
    assert asked == [
        [
            "DL HOMO MILK — 3.25% homogenized milk",
            "GV WHEAT BRD — 100% Whole Wheat Bread",
            "BANANAS",
            "VIENNA SAUS",
            "GV MUG",
        ]
    ]


def test_an_undecodable_line_keeps_its_receipt_name_for_review(asked):
    receipt = build([ReadLine("MB FLVR SML", "871802002160", "2.97")])
    (line,) = receipt.needs_review
    assert (line.name, line.review, line.storage) == ("MB FLVR SML", "name", "pantry")
    assert "not in Open Food Facts" in line.note


def test_fast_spoiling_food_asks_for_the_package_date(asked):
    receipt = build([ReadLine("CHKN THIGHS", "627735999990", "8.12")])
    (line,) = receipt.needs_review
    assert (line.name, line.storage, line.review) == ("Chicken thighs", "fridge", "date")


def test_a_misread_deposit_is_dropped_but_an_unknown_food_line_stays(asked):
    receipt = build(
        [
            ReadLine("BC IMPPOSIT", "40031750035", "0.10"),  # a deposit, misread past the filter
            ReadLine("MB FLVR SML", "871802002160", "2.97"),
        ]
    )
    assert [line.name for line in receipt.needs_review + receipt.matched] == ["MB FLVR SML"]


def test_a_tax_line_the_reader_let_through_is_dropped(asked):
    # From a real read: the model glued "GST/HST" into one word, with a number it took for a code.
    receipt = build(
        [
            ReadLine("GSTZHST", "100000000000", "1.83"),
            ReadLine("MB FLVR SML", "871802002160", "2.97"),
        ]
    )
    assert [line.name for line in receipt.needs_review + receipt.matched] == ["MB FLVR SML"]


def test_the_receipt_date_is_the_purchase_date(asked):
    lines = [ReadLine("CHKN THIGHS", "627735999990", "8.12")]
    bought = date(2026, 11, 11)
    receipt = asyncio.run(build_receipt(lines, TODAY, purchased_on=bought))
    (line,) = receipt.needs_review + receipt.matched
    assert receipt.purchased_on == bought
    assert receipt.date_read
    # Best-before counts from the day it was bought, not the day it was scanned.
    unread = asyncio.run(build_receipt(lines, TODAY))
    from_scan_day = unread.needs_review[0]
    assert line.best_before == from_scan_day.best_before - (TODAY - bought)
    # No date read: it's the scan day, and the app is told so it can ask.
    assert (unread.purchased_on, unread.date_read) == (TODAY, False)


@pytest.mark.parametrize("printed", [date(2026, 11, 25), date(2026, 8, 1), None])
def test_a_future_old_or_missing_date_falls_back_to_today(asked, printed):
    lines = [ReadLine("GV WHEAT BRD", "627735266060", "2.48")]
    receipt = asyncio.run(build_receipt(lines, TODAY, purchased_on=printed))
    assert receipt.purchased_on == TODAY


def test_a_walmart_line_without_a_code_is_dropped(asked):
    receipt = build(
        [
            ReadLine("GV WHEAT BRD", "627735266060", "2.48"),
            ReadLine("*Pin Verified", "", "6.17"),  # footer text read as a line
        ]
    )
    assert [line.name for line in receipt.needs_review + receipt.matched] == ["Whole wheat bread"]
    assert receipt.items_read == 1


def test_a_known_produce_code_names_itself(asked):
    receipt = build(
        [
            ReadLine("GV WHEAT BRD", "627735266060", "2.48"),
            ReadLine("POTATO RUSSE", "000000040720", "2.15"),  # PLU 4072; the decoder had nothing
        ]
    )
    potatoes = by_name(receipt)["Russet potatoes"]
    assert (potatoes.source, potatoes.upc, potatoes.storage) == ("plu", "4072", "pantry")
    assert potatoes.review is None


def test_a_weighed_line_gives_the_amount_bought(asked):
    receipt = build(
        [
            ReadLine("GV WHEAT BRD", "627735266060", "2.48"),
            ReadLine("POTATO RUSSE", "000000040720", "2.15", "1.005 kg", "2.14"),
        ]
    )
    potatoes = by_name(receipt)["Russet potatoes"]
    assert (potatoes.quantity, potatoes.unit) == (1005, "g")
    bread = by_name(receipt)["Whole wheat bread"]
    assert (bread.quantity, bread.unit) == (None, None)  # not weighed, and no size or guess


def test_the_guessed_amount_fills_in_when_nothing_else_says(asked):
    receipt = build(
        [
            ReadLine("CANTALOUPE", "000000040490", "3.97"),  # a PLU sold by the piece
            ReadLine("POTATO RUSSE", "000000040720", "2.15", "1.005 kg", "2.14"),
        ]
    )
    melon = by_name(receipt)["Cantaloupe"]
    assert (melon.quantity, melon.unit) == (1, "count")
    # The printed weight beats the guess.
    potatoes = by_name(receipt)["Russet potatoes"]
    assert (potatoes.quantity, potatoes.unit) == (1005, "g")


@pytest.mark.parametrize(
    ("weight", "per_kg", "price", "grams"),
    [
        ("0.896 kg", "8.11", "7.27", 896),
        ("0.249 kg", "13.19", "3.29", 249),  # the till rounded 3.284 up: still believed
        ("0.986 kg", "8.11", "7.27", None),  # a misread digit: 8.00 ≠ 7.27, so no amount
        ("0.896 kg", "", "7.27", None),  # no price per kg to check it against
        ("", "", "7.27", None),  # not a weighed line (or a model that doesn't read weights)
    ],
)
def test_a_weight_is_only_believed_when_it_matches_the_price(weight, per_kg, price, grams):
    line = ReadLine("GROUND PK", "221247000000", price, weight, per_kg)
    assert receipt_pipeline.weighed_grams(line) == grams


@pytest.mark.parametrize(
    ("size", "amount"),
    [
        ("675 g", (675, "g")),
        ("394 ml", (394, "ml")),
        ("1.89 L", (1890, "ml")),
        ("1,5 kg", (1500, "g")),
        ("12 oz", (340, "g")),  # the PureFoods corned beef
        ("6 x 355 mL", (2130, "ml")),
        ("454 g (1 lb)", (454, "g")),
        ("2 lbs", (907, "g")),
        ("12 fl oz", (355, "ml")),
        ("12 eggs", None),  # not a weight or volume
        ("Family size", None),
        (None, None),
    ],
)
def test_package_amount_reads_open_food_facts_sizes(size, amount):
    assert receipt_pipeline.package_amount(size) == amount


def test_a_packaged_product_gets_its_size_as_the_amount(asked, monkeypatch):
    async def lookup(upc, client=None):
        return {"product_name": "Whole Wheat Bread", "quantity": "675 g"}

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    (bread,) = build([ReadLine("GV WHEAT BRD", "627735266060", "2.48")]).matched
    # Open Food Facts' size beats the decoder's guess (600 g).
    assert (bread.quantity, bread.unit) == (675, "g")


def test_a_canned_product_goes_in_the_pantry(asked, monkeypatch):
    async def lookup(upc, client=None):
        return {"product_name": "Chicken thighs", "categories_tags": ["en:canned-meats"]}

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    # The decoder says "fridge" for chicken thighs; the can says otherwise.
    (line,) = build([ReadLine("CHKN THIGHS", "627735999990", "3.97")]).matched
    assert line.storage == "pantry"


def test_food_named_frozen_goes_in_the_freezer(asked, monkeypatch):
    async def decode(names):
        return [DecodedName(name="frozen corn", storage="pantry", food=True) for _ in names]

    monkeypatch.setattr(receipt_pipeline, "decode_names", decode)
    (corn,) = build([ReadLine("GV CORN", "681131799590", "1.37")]).needs_review
    assert corn.storage == "freezer"


def test_organic_produce_codes_are_known_too():
    assert receipt_pipeline.plu_produce("94011") == ("bananas", "pantry")
    assert receipt_pipeline.plu_produce("4011") == ("bananas", "pantry")
    assert receipt_pipeline.plu_produce("9999") is None


def test_a_short_code_matching_an_unrelated_product_is_ignored(asked, monkeypatch):
    async def lookup(upc, client=None):
        return {"product_name": "Dish soap"}  # what the misread code happens to be

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    # 11 digits: a digit was dropped, and the product shares no word with the line.
    receipt = build([ReadLine("VIENNA SAUS", "06310000619", "1.47")])
    (line,) = receipt.needs_review
    assert line.name == "Vienna sausages"  # named from the receipt, not "Dish soap"
    assert asked == [["VIENNA SAUS"]]


def test_a_short_code_is_trusted_when_the_names_agree(asked, monkeypatch):
    async def lookup(upc, client=None):
        return {"product_name": "Vienna Sausage"}

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    build([ReadLine("VIENNA SAUS", "06310000619", "1.47")])
    assert asked == [["VIENNA SAUS — Vienna Sausage"]]


def test_slow_open_food_facts_runs_out_of_time_but_names_still_decode(asked, monkeypatch):
    async def slow(upc, client=None):
        await asyncio.sleep(60)

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", slow)
    monkeypatch.setattr(receipt_pipeline, "LOOKUP_BUDGET_SECONDS", 0.05)
    receipt = build([ReadLine("VIENNA SAUS", "063100006190", "1.47")])
    assert [line.name for line in receipt.needs_review] == ["Vienna sausages"]


def test_open_food_facts_failing_still_decodes_names(asked, monkeypatch):
    async def down(upc, client=None):
        raise TimeoutError

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", down)
    receipt = build([ReadLine("GV WHEAT BRD", "627735266060", "2.48")])
    assert receipt.items_read == 1
    assert asked == [["GV WHEAT BRD"]]


def test_the_llm_sees_the_brand_and_frozen_food_goes_in_the_freezer(asked, monkeypatch):
    async def lookup(upc, client=None):
        return {
            "product_name": "Lasagna with Meat Sauce",
            "brands": "Great Value, Walmart",
            "categories_tags": ["en:meals", "en:frozen-foods"],
        }

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    receipt = build([ReadLine("GV LASGNA MT", "605388927220", "8.97")])
    assert asked == [["GV LASGNA MT — Lasagna with Meat Sauce (Great Value)"]]
    (line,) = receipt.needs_review + receipt.matched
    assert line.storage == "freezer"  # the decoder had nothing for it ("pantry" by default)


def test_open_food_facts_answers_are_kept_between_receipts(asked, monkeypatch, session_factory):
    looked_up: list[str] = []

    async def lookup(upc, client=None):
        looked_up.append(upc)
        return PRODUCTS.get(upc)  # milk is found; the sausages aren't on Open Food Facts

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", lookup)
    lines = [
        ReadLine("DL HOMO MILK", "068700122000", "3.04"),
        ReadLine("VIENNA SAUS", "063100006190", "1.47"),
    ]
    first = asyncio.run(build_receipt(lines, TODAY, session_factory))
    again = asyncio.run(build_receipt(lines, TODAY, session_factory))

    assert len(looked_up) == 2  # both asked once, "not found" included, then never again
    assert first == again
    assert "Homogenized milk" in [line.name for line in again.matched + again.needs_review]


def test_a_lookup_that_failed_is_tried_again_in_the_same_receipt(
    asked, monkeypatch, session_factory
):
    calls: list[str] = []

    async def flaky(upc, client=None):
        calls.append(upc)
        if len(calls) == 1:
            raise ValueError("Expecting value")  # an HTML error page instead of JSON
        return PRODUCTS.get(upc)

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", flaky)
    lines = [ReadLine("DL HOMO MILK", "068700122000", "3.04")]
    first = asyncio.run(build_receipt(lines, TODAY, session_factory))
    assert len(calls) == 2  # failed, then asked again
    assert asked == [["DL HOMO MILK — 3.25% homogenized milk"]]  # the product was found
    asyncio.run(build_receipt(lines, TODAY, session_factory))
    assert len(calls) == 2  # and kept for the next receipt
    assert [line.name for line in first.matched + first.needs_review] == ["Homogenized milk"]


def test_a_lookup_that_never_answers_is_asked_again_next_time(asked, monkeypatch, session_factory):
    calls: list[str] = []

    async def down(upc, client=None):
        calls.append(upc)
        raise TimeoutError

    monkeypatch.setattr(receipt_pipeline, "lookup_upc", down)
    lines = [ReadLine("DL HOMO MILK", "068700122000", "3.04")]
    asyncio.run(build_receipt(lines, TODAY, session_factory))
    assert len(calls) == 2  # two tries, and no answer is saved
    asyncio.run(build_receipt(lines, TODAY, session_factory))
    assert len(calls) == 4


def test_a_saved_answer_goes_stale(session_factory):
    from datetime import UTC, datetime, timedelta

    from app.db import ProductLookupRow
    from app.services import product_cache

    old = datetime.now(UTC) - timedelta(days=60)
    with session_factory() as session:
        session.add(
            ProductLookupRow(barcode="found", product={"product_name": "Milk"}, checked_at=old)
        )
        session.add(ProductLookupRow(barcode="missing", product=None, checked_at=old))
        session.commit()
    # A found product keeps for 180 days; "not on Open Food Facts" is checked again after 30.
    assert product_cache.load(session_factory, ["found", "missing"]) == {
        "found": {"product_name": "Milk"}
    }
