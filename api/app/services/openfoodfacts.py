"""UPC lookup via the Open Food Facts API.

Docs: https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/tutorial-off-api/

Open Food Facts limits how many products a client can read per minute, and a receipt can have 20+
lines, so a 429 is waited out and retried a few times. Answers (including "not found") are cached
for the life of the server, so repeated items and rescans don't count against the limit.
"""

import asyncio
import logging
from collections import OrderedDict

import httpx

from app.config import get_settings
from app.services.receipt_codes import ReceiptFormat, parse_receipt_code

log = logging.getLogger(__name__)

OFF_URL = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
FIELDS = (
    "code,product_name,product_name_en,product_name_fr,generic_name,brands,quantity,categories_tags"
)
# Some products have no product_name but do have one in English or French, or a generic name.
NAME_FIELDS = ("product_name", "product_name_en", "product_name_fr", "generic_name")

MAX_RETRIES = 3
MAX_WAIT_SECONDS = 10.0  # longest single wait for a rate limit; a longer Retry-After is capped
CACHE_SIZE = 2048

_cache: OrderedDict[str, dict | None] = OrderedDict()
_sleep = asyncio.sleep  # tests swap this out so retries don't really wait


class RateLimitedError(Exception):
    """Open Food Facts kept refusing with 429. The code may well exist, so try again later."""


def product_name(product: dict | None) -> str:
    """The product's name, from the first of NAME_FIELDS that has one, or ""."""
    for field in NAME_FIELDS:
        if name := ((product or {}).get(field) or "").strip():
            return name
    return ""


def clear_cache() -> None:
    _cache.clear()


def _remember(upc: str, product: dict | None) -> dict | None:
    _cache[upc] = product
    _cache.move_to_end(upc)
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return product


def _wait_seconds(res: httpx.Response, attempt: int) -> float:
    try:
        wait = float(res.headers.get("Retry-After", ""))
    except ValueError:
        wait = 2.0**attempt
    return min(max(wait, 0.0), MAX_WAIT_SECONDS)


async def _fetch(client: httpx.AsyncClient, upc: str) -> dict | None:
    headers = {"User-Agent": get_settings().off_user_agent}
    for attempt in range(MAX_RETRIES + 1):
        res = await client.get(OFF_URL.format(code=upc), params={"fields": FIELDS}, headers=headers)
        if res.status_code == 429:
            if attempt == MAX_RETRIES:
                raise RateLimitedError(f"Open Food Facts rate limit while looking up {upc}")
            wait = _wait_seconds(res, attempt)
            log.warning("Open Food Facts rate limit (429) on %s: waiting %.1f s", upc, wait)
            await _sleep(wait)
            continue
        if res.status_code == 404:
            return None
        res.raise_for_status()
        data = res.json()
        return data.get("product") if data.get("status") == 1 else None
    raise AssertionError("unreachable")


async def lookup_upc(upc: str, client: httpx.AsyncClient | None = None) -> dict | None:
    """Basic product info for a UPC/EAN, or None if Open Food Facts doesn't know it.

    Raises RateLimitedError if Open Food Facts is still refusing after the retries, and
    httpx errors for network problems. Neither is cached, so a later call tries again.
    """
    if upc in _cache:
        _cache.move_to_end(upc)
        return _cache[upc]
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=10)
    try:
        return _remember(upc, await _fetch(client, upc))
    finally:
        if own_client:
            await client.aclose()


async def lookup_receipt_code(
    printed: str, client: httpx.AsyncClient | None = None, fmt: ReceiptFormat = "default"
) -> dict | None:
    """Look up a code as printed on a receipt. Returns None for codes that aren't barcodes."""
    code = parse_receipt_code(printed, fmt)
    if code.kind != "barcode":
        return None
    return await lookup_upc(code.value, client)
