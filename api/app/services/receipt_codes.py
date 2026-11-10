"""Turn the item codes printed on receipts into barcodes we can look up.

Walmart and WinCo print a code without the barcode's final check digit, sometimes padded with
zeros and followed by tax-flag letters: "007874235191 F" is the barcode 0078742351919. Some other
stores print the complete 13-digit barcode, which is kept if its check digit is right. Only use
this on codes read from receipts, because a full 12-digit UPC would be treated as missing a digit.
"""

import re
from typing import Literal, NamedTuple

CodeKind = Literal["barcode", "plu", "store", "coupon", "unknown"]

_PRINTED = re.compile(r"(\d+)\s*[A-Za-z]{0,2}")
_STORE_PREFIXES = ("02", "04", "2")  # GS1 restricted ranges: store-weighed and in-store items
_COUPON_PREFIX = "05"


class ReceiptCode(NamedTuple):
    kind: CodeKind
    value: str


def _check_digit(first_twelve: str) -> str:
    total = sum(int(digit) * (3 if i % 2 else 1) for i, digit in enumerate(first_twelve))
    return str(-total % 10)


def parse_receipt_code(printed: str) -> ReceiptCode:
    """Classify a printed code. Only kind "barcode" has a value worth looking up."""
    cleaned = printed.strip()
    match = _PRINTED.fullmatch(cleaned)
    if match is None or len(match[1]) > 13:
        return ReceiptCode("unknown", cleaned)

    digits = match[1]
    significant = digits.lstrip("0")
    if len(significant) in (4, 5):
        return ReceiptCode("plu", significant)
    if len(significant) < 6 or len(digits) < 10:
        return ReceiptCode("unknown", cleaned)

    body = digits[:12].zfill(12)
    if len(digits) == 13 and digits[12] != _check_digit(body):
        return ReceiptCode("unknown", cleaned)
    if body.startswith(_STORE_PREFIXES):
        return ReceiptCode("store", body)
    if body.startswith(_COUPON_PREFIX):
        return ReceiptCode("coupon", body)
    return ReceiptCode("barcode", body + _check_digit(body))
