"""Open Food Facts answers kept in the database (product_lookups), shared by everyone.

The in-memory cache in openfoodfacts.py is lost on every restart, and Open Food Facts answers a
burst of lookups (a long receipt, a few scans in a row) with 429s, which pushed lookups past the
receipt's time budget. Only finished answers are kept: a timeout or a rate limit isn't, so that
barcode is simply tried again next time.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import ProductLookupRow

FOUND_FOR = timedelta(days=180)  # products change names and sizes, slowly
MISSING_FOR = timedelta(days=30)  # Open Food Facts gains products all the time


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def load(factory: sessionmaker[Session], barcodes: list[str]) -> dict[str, dict | None]:
    """The still-fresh answers we have for these barcodes. A barcode Open Food Facts doesn't
    have maps to None; one we haven't asked about recently is left out."""
    if not barcodes:
        return {}
    now = datetime.now(UTC)
    with factory() as session:
        rows = session.scalars(
            select(ProductLookupRow).where(ProductLookupRow.barcode.in_(barcodes))
        ).all()
    return {
        row.barcode: row.product
        for row in rows
        if now - _aware(row.checked_at) < (FOUND_FOR if row.product else MISSING_FOR)
    }


def save(factory: sessionmaker[Session], answers: dict[str, dict | None]) -> None:
    if not answers:
        return
    now = datetime.now(UTC)
    with factory() as session:
        for barcode, product in answers.items():
            session.merge(ProductLookupRow(barcode=barcode, product=product, checked_at=now))
        session.commit()
