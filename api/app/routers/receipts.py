from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import UnidentifiedImageError

from app.auth import UserDep
from app.models import ReceiptLine, ReceiptResult, Source, Storage
from app.services import receipt_reader
from app.services.foodkeeper import estimate_best_before
from app.services.receipt_pipeline import build_receipt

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
        sample=True,
    )


@router.post("", response_model=ReceiptResult)
async def upload_receipt(
    _user_id: UserDep,
    image: UploadFile = File(...),
    corners: str | None = Form(None),
) -> ReceiptResult:
    """Receipt photo -> parsed lines, ready for the Review receipt screen to save.

    The receipt reader (services.receipt_reader) reads the lines, then services.receipt_pipeline
    looks up each code, decodes names with one LLM call (names are stripped of private details
    first) and estimates best-before dates. Without the reader installed this returns the sample
    receipt, marked sample so it can't be saved.

    `corners` is the crop the user set on the phone (receipt_reader.parse_corners): the receipt
    is cut out and squared up before reading, which the reader needs to read well.
    """
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Upload an image of the receipt")
    try:
        crop = receipt_reader.parse_corners(corners) if corners else None
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if not receipt_reader.available():
        return _stub_receipt(date.today())

    data = await image.read()
    try:
        lines = await run_in_threadpool(receipt_reader.read_lines, data, crop)
    except UnidentifiedImageError as err:
        raise HTTPException(status_code=415, detail="That photo couldn't be opened") from err
    return await build_receipt(lines, date.today())
