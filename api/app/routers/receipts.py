import logging
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)
from fastapi.concurrency import run_in_threadpool
from PIL import UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app import notify
from app.auth import UserDep
from app.config import get_settings
from app.db import PushSubscriptionRow, ReceiptScanRow, get_session_factory
from app.models import ReceiptLine, ReceiptResult, ReceiptScan, Source, Storage
from app.routers.pantry import SessionDep
from app.services import receipt_reader
from app.services.foodkeeper import estimate_best_before
from app.services.receipt_pipeline import build_receipt
from app.services.receipt_reader import Corners

log = logging.getLogger(__name__)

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


NOT_A_PHOTO = "That photo couldn't be opened. Try another photo."
FactoryDep = Annotated[sessionmaker[Session], Depends(get_session_factory)]


async def _photo(image: UploadFile, corners: str | None) -> tuple[bytes, Corners | None]:
    """The upload's bytes and crop, or a 415/422 with a plain message."""
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Upload an image of the receipt")
    try:
        crop = receipt_reader.parse_corners(corners) if corners else None
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    return await image.read(), crop


async def scan_receipt(
    data: bytes, crop: Corners | None, factory: sessionmaker[Session] | None = None
) -> ReceiptResult:
    """Read a receipt photo into pantry lines. Without the reader installed: the sample receipt.

    The receipt reader (services.receipt_reader) cuts the receipt out along the user's crop and
    reads the lines, then services.receipt_pipeline looks up each code, decodes names with one
    LLM call (names are stripped of private details first) and estimates best-before dates.
    """
    if not receipt_reader.available():
        return _stub_receipt(date.today())
    read = await run_in_threadpool(receipt_reader.read_lines, data, crop)
    return await build_receipt(
        read.lines,
        date.today(),
        factory,
        purchased_on=read.purchased_on,
        items_printed=read.items_sold,
    )


@router.post("", response_model=ReceiptResult)
async def upload_receipt(
    _user_id: UserDep,
    factory: FactoryDep,
    image: UploadFile = File(...),
    corners: str | None = Form(None),
) -> ReceiptResult:
    """Receipt photo -> parsed lines, read while the request waits. The app uses /receipts/scans,
    which reads in the background instead.

    `corners` is the crop the user set on the phone (receipt_reader.parse_corners).
    """
    data, crop = await _photo(image, corners)
    try:
        return await scan_receipt(data, crop, factory)
    except UnidentifiedImageError as err:
        raise HTTPException(status_code=415, detail=NOT_A_PHOTO) from err


# ---------------------------------------------------------------------------------------------
# Background scans: the upload answers at once, the app polls, and a push goes out if it's closed.
# ---------------------------------------------------------------------------------------------

# Still "reading" by then: the server restarted mid-read. Long enough for the receipt reader
# Space to wake up (a minute or two) and read a long receipt on its CPUs.
STALE_AFTER = timedelta(minutes=10)
PUSH_IF_QUIET_FOR = timedelta(seconds=10)  # the app polls every few seconds while it's open
LATEST_WITHIN = timedelta(days=1)  # an unreviewed scan older than this isn't brought back


def _aware(moment: datetime) -> datetime:
    """SQLite hands datetimes back without their timezone; they were stored in UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _view(row: ReceiptScanRow) -> ReceiptScan:
    receipt = ReceiptResult.model_validate(row.result) if row.result else None
    return ReceiptScan(id=row.id, status=row.status, receipt=receipt, error=row.error)


def _own_scan(session: Session, user_id: str, scan_id: str) -> ReceiptScanRow:
    row = session.get(ReceiptScanRow, scan_id)
    if row is None or row.user_id != user_id:  # someone else's scan is a 404, like pantry items
        raise HTTPException(status_code=404, detail="Scan not found")
    if row.status == "reading" and datetime.now(UTC) - _aware(row.created_at) > STALE_AFTER:
        row.status, row.error = "failed", "Reading stopped part way. Try scanning it again."
        session.commit()
    return row


def _summary(receipt: ReceiptResult) -> str:
    items = len(receipt.needs_review) + len(receipt.matched)
    to_check = len(receipt.needs_review)
    store = f"{receipt.store} receipt" if receipt.store else "Receipt"
    text = f"{store}: {items} item{'' if items == 1 else 's'}"
    return f"{text}, {to_check} to check" if to_check else text


def _push_ready(session: Session, row: ReceiptScanRow) -> None:
    """Tell the user's devices the scan is done, unless the app is open (it's polling)."""
    settings = get_settings()
    quiet = datetime.now(UTC) - _aware(row.last_polled_at) > PUSH_IF_QUIET_FOR
    if not (settings.push_enabled and quiet):
        return
    if row.status == "ready" and row.result:
        payload = {
            "title": "Receipt ready to review",
            "body": _summary(ReceiptResult.model_validate(row.result)),
            "url": f"/app/scan/review?scan={row.id}",
        }
    else:
        payload = {"title": "Couldn't read your receipt", "body": row.error, "url": "/app"}
    payload["tag"] = "receipt-scan"
    query = select(PushSubscriptionRow).where(PushSubscriptionRow.user_id == row.user_id)
    for device in session.scalars(query).all():
        if not notify.send(device, payload, settings):
            session.delete(device)  # the browser unsubscribed or the device is gone
    session.commit()


async def _read_in_background(
    scan_id: str, data: bytes, crop: Corners | None, factory: sessionmaker[Session]
) -> None:
    try:
        receipt = await scan_receipt(data, crop, factory)
        status, result, error = "ready", receipt.model_dump(mode="json"), ""
    except UnidentifiedImageError:
        status, result, error = "failed", None, NOT_A_PHOTO
    except Exception:
        log.exception("receipt scan %s failed", scan_id)
        status, result, error = "failed", None, "Something went wrong reading it. Try again."
    with factory() as session:
        row = session.get(ReceiptScanRow, scan_id)
        if row is None:
            return
        row.status, row.result, row.error = status, result, error
        session.commit()
        try:
            await run_in_threadpool(_push_ready, session, row)
        except Exception:  # a failed push mustn't lose the scan; the banner still shows it
            log.exception("receipt scan %s: push failed", scan_id)


@router.post("/scans", response_model=ReceiptScan, status_code=202)
async def start_scan(
    user_id: UserDep,
    session: SessionDep,
    factory: FactoryDep,
    background: BackgroundTasks,
    image: UploadFile = File(...),
    corners: str | None = Form(None),
) -> ReceiptScan:
    """Start reading a receipt photo and answer at once; the app polls GET /receipts/scans/{id}.

    The photo is only kept in memory while it's read, never stored.
    """
    data, crop = await _photo(image, corners)
    row = ReceiptScanRow(user_id=user_id)
    session.add(row)
    session.commit()
    background.add_task(_read_in_background, row.id, data, crop, factory)
    return _view(row)


@router.get("/scans/latest", response_model=ReceiptScan | None)
def latest_scan(user_id: UserDep, session: SessionDep) -> ReceiptScan | Response:
    """The newest scan not yet saved or dismissed, so the app can bring its banner back after a
    reload or on another device. 204 when there isn't one."""
    since = datetime.now(UTC) - LATEST_WITHIN
    query = (
        select(ReceiptScanRow)
        .where(
            ReceiptScanRow.user_id == user_id,
            ReceiptScanRow.resolved_at.is_(None),
            ReceiptScanRow.created_at >= since,
        )
        .order_by(ReceiptScanRow.created_at.desc())
        .limit(1)
    )
    row = session.scalars(query).first()
    if row is None:
        return Response(status_code=204)
    return _view(_own_scan(session, user_id, row.id))


@router.get("/scans/{scan_id}", response_model=ReceiptScan)
def get_scan(scan_id: str, user_id: UserDep, session: SessionDep) -> ReceiptScan:
    row = _own_scan(session, user_id, scan_id)
    row.last_polled_at = datetime.now(UTC)
    session.commit()
    return _view(row)


@router.post("/scans/{scan_id}/resolve", status_code=204)
def resolve_scan(scan_id: str, user_id: UserDep, session: SessionDep) -> Response:
    """Saved to the pantry or dismissed: stop showing it."""
    row = _own_scan(session, user_id, scan_id)
    row.resolved_at = row.resolved_at or datetime.now(UTC)
    session.commit()
    return Response(status_code=204)
