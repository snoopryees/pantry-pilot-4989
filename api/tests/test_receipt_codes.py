import asyncio

import httpx
import pytest

from app.services import openfoodfacts
from app.services.openfoodfacts import RateLimitedError, lookup_receipt_code, lookup_upc
from app.services.receipt_codes import (
    ReceiptCode,
    code_format,
    detect_receipt_format,
    parse_receipt_code,
)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        # Walmart: 12 digits, check digit left off (expected values confirmed on Open Food Facts).
        ("007874235191", ReceiptCode("barcode", "0078742351919")),
        ("001312000026 F", ReceiptCode("barcode", "0013120000263")),
        ("061611206143 F", ReceiptCode("barcode", "0616112061435")),
        # WinCo: leading zeros dropped as well.
        ("7045900558", ReceiptCode("barcode", "0070459005581")),
        ("74295503660", ReceiptCode("barcode", "0742955036603")),
        # Stores that print the complete 13-digit barcode.
        ("9555023304662", ReceiptCode("barcode", "9555023304662")),
        ("9555023304663", ReceiptCode("unknown", "9555023304663")),
        ("2300000017984", ReceiptCode("store", "230000001798")),
        # Produce, with tax-flag letters after the padded code.
        ("000000004011KF", ReceiptCode("plu", "4011")),
        ("000000004046KI", ReceiptCode("plu", "4046")),
        ("94011", ReceiptCode("plu", "94011")),
        # Store-weighed items and coupons have no product record to find.
        ("20167400000", ReceiptCode("store", "020167400000")),
        ("020533960343 F", ReceiptCode("store", "020533960343")),
        ("052310037000", ReceiptCode("coupon", "052310037000")),
        # Department codes and things that aren't codes at all.
        ("000000000003K", ReceiptCode("unknown", "000000000003K")),
        ("12345678", ReceiptCode("unknown", "12345678")),
        ("12345678901234", ReceiptCode("unknown", "12345678901234")),
        ("GV WATER", ReceiptCode("unknown", "GV WATER")),
        ("", ReceiptCode("unknown", "")),
    ],
)
def test_parse_receipt_code(printed, expected):
    assert parse_receipt_code(printed) == expected


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        # Real Walmart Canada receipts: the UPC-A with 0 printed for its check digit. The barcodes
        # were confirmed on Open Food Facts (Great Value Pizza Bun, Good Leaf Magic Broccoli,
        # Broghies, Honey Nut Cheerios Lower Sugar, Sunset Flavor Bombs tomatoes).
        ("627735267970 D", ReceiptCode("barcode", "0627735267975")),
        ("628451714550 D", ReceiptCode("barcode", "0628451714552")),
        ("850428001900 D", ReceiptCode("barcode", "0850428001901")),
        ("065633234510 D", ReceiptCode("barcode", "0065633234512")),
        # A Canadian 05 company prefix, not a coupon.
        ("057836021900 D", ReceiptCode("barcode", "0057836021907")),
        # Clothing has a barcode too; the lookup just won't find food.
        ("627999028370 E", ReceiptCode("barcode", "0627999028374")),
        # A complete UPC-A, with its real check digit, is read the same way.
        ("627735267975", ReceiptCode("barcode", "0627735267975")),
        # Any other last digit: an imported product's EAN-13 without its check digit
        # (PureFoods corned beef, from a Richmond BC receipt)...
        ("480888701145 D", ReceiptCode("barcode", "4808887011456")),
        # ...unless it starts with 0, which only a UPC does: then the code was misread.
        ("056200780675", ReceiptCode("unknown", "056200780675")),
        # Store-weighed items (UPC-A starting with 2) keep their meaning.
        ("205339603400", ReceiptCode("store", "020533960340")),
        # Loose produce (Winnipeg receipt): the PLU, padded, then the same 0.
        ("000000040110", ReceiptCode("plu", "4011")),
        ("000000045890 D", ReceiptCode("plu", "4589")),
        # Codes that aren't 12 digits follow the default rules.
        ("4011", ReceiptCode("plu", "4011")),
        ("GV WATER", ReceiptCode("unknown", "GV WATER")),
    ],
)
def test_parse_walmart_canada_codes(printed, expected):
    assert parse_receipt_code(printed, "walmart_ca") == expected


def test_walmart_canada_codes_read_wrong_without_the_format():
    # The reason the format matters: the default rules call these tomatoes a coupon.
    assert parse_receipt_code("057836021900 D").kind == "coupon"


@pytest.mark.parametrize(
    "printed",
    # Real Costco lines. 5720 (strawberries) and 24701 (Haagen-Dazs) look like produce PLUs, and
    # the discount line's 0000392192 looks like a barcode, but they're all Costco item numbers.
    ["1704012", "347937", "5720", "24701", "0000392192"],
)
def test_costco_codes_are_item_numbers(printed):
    assert parse_receipt_code(printed, "costco") == ReceiptCode("item_number", printed)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Walmart\nSURVEY.WALMART.CA\n805 BOYD ST", "walmart_ca"),
        ("WALMART\nNEW WESTMINSTER, BC V3M 5X2", "walmart_ca"),
        ("Walmart\nSUBTOTAL 36.96\nGST 5.0000 % 1.50", "walmart_ca"),
        ("WAL*MART SUPERCENTER\nDALLAS TX 75201\nTAX 8.25%", "default"),
        ("COSTCO WHOLESALE\nRichmond #54", "costco"),
        ("WINCO FOODS\nBOISE ID", "default"),
        ("", "default"),
    ],
)
def test_detect_receipt_format(text, expected):
    assert detect_receipt_format(text) == expected


# Real Walmart Canada receipts print codes two ways, so the codes decide the format.
ONTARIO_2023 = ["006202000084 D", "006284721023 D", "062891564179 D", "060538876501 D"]
BC_2026 = ["627735267970 D", "628451714550 D", "850428001900 D"]


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        (ONTARIO_2023, "default"),  # Nutella's UPC without its check digit, US style
        (BC_2026, "walmart_ca"),  # every code ends in the 0 that stands for the check digit
        (["000000040110", "628915009910"], "walmart_ca"),  # Winnipeg, with produce
        (["627735267970"], "walmart_ca"),  # one code can't tell; current receipts end in 0
        # A long BC receipt with one misread line: still Walmart Canada.
        ([*BC_2026, "628915009910", "507156672345"], "walmart_ca"),
        (["627735267970", "507156672345"], "default"),  # half and half: can't tell
        (["4011", "GV WATER"], "default"),  # no 12-digit codes at all
        ([], "default"),
    ],
)
def test_code_format(codes, expected):
    assert code_format(codes) == expected


def test_a_canadian_walmart_receipt_uses_its_codes_to_pick_the_format():
    header = "WALMART\nBRAMPTON, ON\nL6X 0Z8\nHST 13.0000%"
    assert detect_receipt_format(header, ONTARIO_2023) == "default"
    assert detect_receipt_format(header, BC_2026) == "walmart_ca"
    # The Ontario codes read the Canadian way would find nothing: Nutella only reads right here.
    assert parse_receipt_code("006202000084 D").value == "0062020000842"


def run_lookup(coro_factory, handler, monkeypatch=None):
    """Run a lookup against a fake Open Food Facts. Returns (result, URL paths called, waits)."""
    calls: list[str] = []
    waits: list[float] = []

    def record(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return handler(request, len(calls))

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    if monkeypatch is not None:
        monkeypatch.setattr(openfoodfacts, "_sleep", fake_sleep)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            return await coro_factory(client)

    return asyncio.run(run()), calls, waits


def found(request: httpx.Request, call: int) -> httpx.Response:
    return httpx.Response(200, json={"status": 1, "product": {"product_name": "Water"}})


def lookup_with_fake_api(printed: str, fmt="default") -> tuple[dict | None, list[str]]:
    """Run lookup_receipt_code against a fake API and return the result and the URLs called."""
    product, calls, _ = run_lookup(lambda c: lookup_receipt_code(printed, c, fmt), found)
    return product, calls


def test_lookup_uses_the_rebuilt_barcode():
    product, calls = lookup_with_fake_api("007874235191 F")

    assert product == {"product_name": "Water"}
    assert calls == ["/api/v2/product/0078742351919.json"]


@pytest.mark.parametrize("printed", ["000000004011KF", "20167400000", "052310037000", "GALE"])
def test_lookup_skips_codes_that_are_not_barcodes(printed):
    product, calls = lookup_with_fake_api(printed)

    assert product is None
    assert calls == []


def test_lookup_reads_walmart_canada_codes():
    _, calls = lookup_with_fake_api("057836021900 D", "walmart_ca")

    assert calls == ["/api/v2/product/0057836021907.json"]


def test_lookup_never_sends_costco_item_numbers():
    product, calls = lookup_with_fake_api("1704012", "costco")

    assert product is None
    assert calls == []


def test_lookup_waits_out_a_rate_limit(monkeypatch):
    def limited_twice(request, call):
        if call <= 2:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return found(request, call)

    product, calls, waits = run_lookup(
        lambda c: lookup_upc("0627735267975", c), limited_twice, monkeypatch
    )

    assert product == {"product_name": "Water"}
    assert len(calls) == 3
    assert waits == [3.0, 3.0]


def test_rate_limit_waits_are_capped_and_back_off_without_retry_after(monkeypatch):
    def limited(request, call):
        if call == 1:
            return httpx.Response(429, headers={"Retry-After": "3600"})
        if call == 2:
            return httpx.Response(429)
        return found(request, call)

    _, _, waits = run_lookup(lambda c: lookup_upc("0627735267975", c), limited, monkeypatch)

    assert waits == [openfoodfacts.MAX_WAIT_SECONDS, 2.0]


def test_lookup_gives_up_after_the_retries_and_does_not_cache_it(monkeypatch):
    always_limited = lambda request, call: httpx.Response(429)  # noqa: E731

    with pytest.raises(RateLimitedError):
        run_lookup(lambda c: lookup_upc("0627735267975", c), always_limited, monkeypatch)

    # Once the limit lifts, the code is looked up again rather than remembered as missing.
    product, calls, _ = run_lookup(lambda c: lookup_upc("0627735267975", c), found, monkeypatch)
    assert product == {"product_name": "Water"}
    assert len(calls) == 1


def test_answers_are_cached_including_not_found():
    not_found = lambda request, call: httpx.Response(404)  # noqa: E731

    async def twice(client, upc):
        return [await lookup_upc(upc, client), await lookup_upc(upc, client)]

    products, calls, _ = run_lookup(lambda c: twice(c, "0627735267975"), found)
    assert products == [{"product_name": "Water"}] * 2
    assert len(calls) == 1

    products, calls, _ = run_lookup(lambda c: twice(c, "0627999028374"), not_found)
    assert products == [None, None]
    assert len(calls) == 1
