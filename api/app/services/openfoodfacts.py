"""UPC lookup via the Open Food Facts API.

Docs: https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/tutorial-off-api/
"""

import httpx

from app.config import get_settings
from app.services.receipt_codes import parse_receipt_code

OFF_URL = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
FIELDS = "code,product_name,brands,quantity,categories_tags"


async def lookup_upc(upc: str, client: httpx.AsyncClient | None = None) -> dict | None:
    """Return basic product info for a UPC/EAN, or None if Open Food Facts doesn't know it."""
    headers = {"User-Agent": get_settings().off_user_agent}
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=10)
    try:
        res = await client.get(OFF_URL.format(code=upc), params={"fields": FIELDS}, headers=headers)
        if res.status_code == 404:
            return None
        res.raise_for_status()
        data = res.json()
        if data.get("status") != 1:
            return None
        return data.get("product")
    finally:
        if own_client:
            await client.aclose()


async def lookup_receipt_code(printed: str, client: httpx.AsyncClient | None = None) -> dict | None:
    """Look up a code as printed on a receipt. Returns None for codes that aren't barcodes."""
    code = parse_receipt_code(printed)
    if code.kind != "barcode":
        return None
    return await lookup_upc(code.value, client)
