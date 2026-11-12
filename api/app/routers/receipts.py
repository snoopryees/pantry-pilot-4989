from fastapi import APIRouter, File, HTTPException, UploadFile

from app.auth import UserDep
from app.models import Chip, ReceiptLine, ReceiptResult

router = APIRouter(prefix="/receipts", tags=["receipts"])


@router.post("", response_model=ReceiptResult)
async def upload_receipt(_user_id: UserDep, image: UploadFile = File(...)) -> ReceiptResult:
    """Receipt photo -> parsed lines.

    TODO (ingestion pipeline):
      1. Donut receipt reader (ml/receipt_reader) -> UPC, name, weight, purchase date per line
      2. services.privacy.strip_sensitive() before anything reaches an LLM
      3. services.openfoodfacts.lookup_receipt_code() per code, LLM name decoding as fallback
      4. services.foodkeeper.estimate_best_before() per item
    """
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Upload an image of the receipt")

    # Stub response until the Donut model is wired in.
    return ReceiptResult(
        store="Walmart",
        date="Oct 21",
        items_read=12,
        needs_review=[
            ReceiptLine(
                id="r1",
                name="Unknown item",
                note="UPC 0628915004417 not in Open Food Facts",
                chip=Chip(variant="neutral", label="Name it"),
            ),
        ],
        matched=[
            ReceiptLine(
                id="m1",
                name="Milk 2%, 4 L",
                note="Fridge · est. best-before Oct 28",
                chip=Chip(variant="fresh", label="7 days"),
            ),
        ],
        more_matched=10,
    )
