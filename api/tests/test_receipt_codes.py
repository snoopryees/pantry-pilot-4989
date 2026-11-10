import asyncio

import httpx
import pytest

from app.services.openfoodfacts import lookup_receipt_code
from app.services.receipt_codes import ReceiptCode, parse_receipt_code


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


def lookup_with_fake_api(printed: str) -> tuple[dict | None, list[str]]:
    """Run lookup_receipt_code against a fake API and return the result and the URLs called."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={"status": 1, "product": {"product_name": "Water"}})

    async def run() -> dict | None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await lookup_receipt_code(printed, client)

    return asyncio.run(run()), calls


def test_lookup_uses_the_rebuilt_barcode():
    product, calls = lookup_with_fake_api("007874235191 F")

    assert product == {"product_name": "Water"}
    assert calls == ["/api/v2/product/0078742351919.json"]


@pytest.mark.parametrize("printed", ["000000004011KF", "20167400000", "052310037000", "GALE"])
def test_lookup_skips_codes_that_are_not_barcodes(printed):
    product, calls = lookup_with_fake_api(printed)

    assert product is None
    assert calls == []
