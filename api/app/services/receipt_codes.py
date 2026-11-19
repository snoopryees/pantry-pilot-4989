"""Turn the item codes printed on receipts into barcodes we can look up.

How a store prints its codes depends on the store, so the parser takes a receipt format:

- "default": Walmart US and WinCo print a code without the barcode's final check digit, sometimes
  padded with zeros and followed by tax-flag letters: "007874235191 F" is the barcode
  0078742351919. Some other stores print the complete 13-digit barcode, which is kept if its check
  digit is right.
- "walmart_ca": Walmart Canada prints the 12-digit UPC-A with a 0 where the check digit goes:
  "627735267970 D" is the UPC-A 627735267975 (barcode 0627735267975).
- "costco": Costco prints its own item numbers ("1704012 WELCH'S 60CT"), which aren't barcodes,
  so the item has to be found by its name instead.

`detect_receipt_format` picks the format from the receipt's text. Only use the parser on codes
read from receipts, because a full 12-digit UPC would be treated as missing a digit.
"""

import re
from typing import Literal, NamedTuple

CodeKind = Literal["barcode", "plu", "store", "coupon", "item_number", "unknown"]
ReceiptFormat = Literal["default", "walmart_ca", "costco"]

_PRINTED = re.compile(r"(\d+)\s*[A-Za-z]{0,2}")
_STORE_PREFIXES = ("02", "04", "2")  # GS1 restricted ranges: store-weighed and in-store items
_COUPON_PREFIX = "05"
_CANADIAN_POSTAL_CODE = re.compile(r"\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b")
_CANADIAN_TAX = re.compile(r"\b(GST|PST|HST)\b")


class ReceiptCode(NamedTuple):
    kind: CodeKind
    value: str


def _check_digit(first_twelve: str) -> str:
    total = sum(int(digit) * (3 if i % 2 else 1) for i, digit in enumerate(first_twelve))
    return str(-total % 10)


def detect_receipt_format(text: str, codes: list[str] | None = None) -> ReceiptFormat:
    """Which store format a receipt is in. Unknown stores get "default".

    Walmart Canada receipts come in both code formats (an Ontario receipt from 2023 prints US-style
    codes; BC and Manitoba receipts print the newer 0-for-check-digit form), so when the printed
    codes are given they decide (see code_format); the text only says it's a Canadian Walmart.
    """
    lowered = text.lower()
    if "costco" in lowered:
        return "costco"
    canadian = (
        "walmart.ca" in lowered
        or _CANADIAN_POSTAL_CODE.search(text.upper()) is not None
        or _CANADIAN_TAX.search(text.upper()) is not None
    )
    if "walmart" in lowered and canadian:
        return code_format(codes) if codes else "walmart_ca"
    return "default"


def code_format(codes: list[str]) -> ReceiptFormat:
    """The format a Walmart receipt's codes are in, from the codes alone.

    In the newer Walmart Canada form every 12-digit code ends in 0 (the check digit's place). In
    the US form the last digit is a real digit of the UPC, so it's 0 only one time in ten: when at
    least 80% of the 12-digit codes end in 0 it's "walmart_ca". Not all of them, because a
    misread line on a long receipt (junk digits) shouldn't flip the whole receipt to the wrong
    format. A single code can't tell, so it's read as "walmart_ca" if it ends in 0, which is
    right for current Canadian receipts.
    """
    twelve = [m[1] for c in codes if (m := _PRINTED.fullmatch(c.strip())) and len(m[1]) == 12]
    zeros = sum(code.endswith("0") for code in twelve)
    if twelve and zeros >= WALMART_CA_SHARE * len(twelve):
        return "walmart_ca"
    return "default"


WALMART_CA_SHARE = 0.8


def _classify(body: str) -> ReceiptCode:
    """A barcode from the first 12 digits of its 13-digit form, unless it can't be looked up."""
    if body.startswith(_STORE_PREFIXES):
        return ReceiptCode("store", body)
    if body.startswith(_COUPON_PREFIX):
        return ReceiptCode("coupon", body)
    return ReceiptCode("barcode", body + _check_digit(body))


def _walmart_ca(digits: str) -> ReceiptCode | None:
    """A Walmart Canada UPC-A, or None to fall back to the default rules."""
    if len(digits) != 12:
        return None
    upc_first_eleven = digits[:11]
    # Loose produce: "000000040110" is PLU 4011 with the same 0 after it.
    if len(upc_first_eleven.lstrip("0")) in (4, 5) and digits[11] == "0":
        return ReceiptCode("plu", upc_first_eleven.lstrip("0"))
    body = "0" + upc_first_eleven
    # The last digit is printed as 0. A complete UPC-A, with its real check digit, also works.
    if digits[11] not in ("0", _check_digit(body)):
        # Not a UPC-A. An imported product's 13-digit EAN is printed as its first 12 digits,
        # without the check digit ("480888701145", PureFoods corned beef, is 4808887011456).
        # A real EAN-13 never starts with 0 (that's a UPC), so a code that does was misread.
        # Any other one may be misread too: a lookup usually finds nothing then, and a match
        # should still resemble the receipt's name.
        if digits.startswith("0"):
            return ReceiptCode("unknown", digits)
        return _classify(digits)
    return _classify(body)


def parse_receipt_code(printed: str, fmt: ReceiptFormat = "default") -> ReceiptCode:
    """Classify a printed code. Only kind "barcode" has a value worth looking up."""
    cleaned = printed.strip()
    match = _PRINTED.fullmatch(cleaned)
    if match is None or len(match[1]) > 13:
        return ReceiptCode("unknown", cleaned)

    digits = match[1]
    if fmt == "costco":
        return ReceiptCode("item_number", digits)
    if fmt == "walmart_ca" and (code := _walmart_ca(digits)) is not None:
        return code

    significant = digits.lstrip("0")
    if len(significant) in (4, 5):
        return ReceiptCode("plu", significant)
    if len(significant) < 6 or len(digits) < 10:
        return ReceiptCode("unknown", cleaned)

    body = digits[:12].zfill(12)
    if len(digits) == 13 and digits[12] != _check_digit(body):
        return ReceiptCode("unknown", cleaned)
    return _classify(body)
