from datetime import date

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.auth import UserDep
from app.models import ReceiptLine, ReceiptResult, Source, Storage
from app.services.foodkeeper import estimate_best_before

router = APIRouter(prefix="/receipts", tags=["receipts"])

SPOILS_FAST = "Spoils fast. Add the package date?"

# (name, storage, source, upc) for the stub's matched lines.
_STUB_MATCHED: list[tuple[str, Storage, Source, str | None]] = [
    ("Milk 2%, 4 L", "fridge", "upc", "0055872004004"),
    ("Large eggs, 12", "fridge", "upc", None),
    ("Whole wheat bread", "pantry", "upc", None),
    ("Bananas", "pantry", "plu", "4011"),
    ("Cheddar cheese", "fridge", "upc", None),
    ("Greek yogurt", "fridge", "upc", None),
    ("Long grain rice", "pantry", "upc", None),
    ("Spaghetti", "pantry", "upc", None),
    ("Gala apples", "fridge", "plu", "4133"),
]


def _stub_receipt(today: date) -> ReceiptResult:
    def line(id: str, name: str, storage: Storage, **extra) -> ReceiptLine:
        best_before = estimate_best_before(today, storage, name=name)
        return ReceiptLine(id=id, name=name, storage=storage, best_before=best_before, **extra)

    needs_review = [
        ReceiptLine(
            id="r1",
            name="Unknown item",
            storage="pantry",
            upc="0628915004417",
            note="UPC 0628915004417 not in Open Food Facts",
            review="name",
        ),
        line("r2", "Chicken thighs", "fridge", note=SPOILS_FAST, review="date"),
        line("r3", "Spinach, bagged", "fridge", note=SPOILS_FAST, review="date"),
    ]
    matched = [
        line(f"m{i}", name, storage, source=source, upc=upc)
        for i, (name, storage, source, upc) in enumerate(_STUB_MATCHED, start=1)
    ]
    return ReceiptResult(
        store="Walmart",
        purchased_on=today,
        items_read=len(needs_review) + len(matched),
        needs_review=needs_review,
        matched=matched,
    )


@router.post("", response_model=ReceiptResult)
async def upload_receipt(_user_id: UserDep, image: UploadFile = File(...)) -> ReceiptResult:
    """Receipt photo -> parsed lines, ready for the Review receipt screen to save.

    TODO (ingestion pipeline):
      1. Donut receipt reader (ml/receipt_reader) -> UPC, name, weight, purchase date per line
      2. services.privacy.strip_sensitive() before anything reaches an LLM
      3. services.openfoodfacts.lookup_receipt_code() per code, LLM name decoding as fallback
      4. services.foodkeeper.estimate_best_before() per item
    """
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Upload an image of the receipt")

    # Stub response until the Donut model is wired in: a typical Walmart shop bought today.
    return _stub_receipt(date.today())
