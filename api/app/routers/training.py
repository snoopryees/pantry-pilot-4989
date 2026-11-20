"""Haul photos for training the grocery detector, with the boxes the user fixed on Add loose items.

This is the one place the app keeps a photo. Sharing is on by default and can be turned off on the
Profile tab, which can also delete every photo the user shared.
"""

import io
import json
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth import UserDep
from app.config import get_settings
from app.db import TrainingOptOutRow, TrainingPhotoRow
from app.models import TrainingBox, TrainingPhotoSaved, TrainingSettings, TrainingSettingsUpdate
from app.routers.pantry import SessionDep
from app.routers.receipts import FactoryDep
from app.services import roboflow
from app.services.haul import LABELS

router = APIRouter(prefix="/training", tags=["training"])

MAX_SIDE = 1280  # long side of the stored photo: plenty for the detector's 640 px input
MAX_UPLOAD = 15 * 1024 * 1024  # bytes
MAX_BOXES = 300  # the detector's own limit
JPEG_QUALITY = 85

_boxes_adapter = TypeAdapter(list[TrainingBox])


def _sharing(session: Session, user_id: str) -> bool:
    return session.get(TrainingOptOutRow, user_id) is None


def _settings(session: Session, user_id: str) -> TrainingSettings:
    count = session.scalar(
        select(func.count())
        .select_from(TrainingPhotoRow)
        .where(TrainingPhotoRow.user_id == user_id)
    )
    return TrainingSettings(share=_sharing(session, user_id), photo_count=count or 0)


@router.get("/settings", response_model=TrainingSettings)
def get_training_settings(session: SessionDep, user_id: UserDep) -> TrainingSettings:
    return _settings(session, user_id)


@router.put("/settings", response_model=TrainingSettings)
def save_training_settings(
    body: TrainingSettingsUpdate, session: SessionDep, user_id: UserDep
) -> TrainingSettings:
    """Turning sharing off stops new photos being kept. The ones already shared stay until the
    user deletes them (DELETE /training/photos)."""
    opted_out = session.get(TrainingOptOutRow, user_id)
    if body.share and opted_out:
        session.delete(opted_out)
    elif not body.share and not opted_out:
        session.add(TrainingOptOutRow(user_id=user_id))
    session.commit()
    return _settings(session, user_id)


def _boxes(raw: str, field: str) -> list[dict]:
    """Parse a JSON list of boxes. Labels must be foods the app knows, so the export can number
    them like ml/grocery_detector/data.yaml."""
    try:
        boxes = _boxes_adapter.validate_python(json.loads(raw))
    except (ValueError, ValidationError) as err:
        raise HTTPException(status_code=422, detail=f"{field}: not a list of boxes") from err
    if len(boxes) > MAX_BOXES:
        raise HTTPException(status_code=422, detail=f"{field}: at most {MAX_BOXES} boxes")
    unknown = sorted({box.label for box in boxes} - set(LABELS))
    if unknown:
        raise HTTPException(status_code=422, detail=f"{field}: unknown foods {unknown}")
    return [box.model_dump() for box in boxes]


def _reencode(data: bytes) -> tuple[bytes, int, int]:
    """Upright, at most MAX_SIDE on the long side, as a JPEG with no metadata (EXIF can hold
    where the photo was taken)."""
    with Image.open(io.BytesIO(data)) as image:
        upright = ImageOps.exif_transpose(image).convert("RGB")
    upright.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    upright.save(out, format="JPEG", quality=JPEG_QUALITY)
    return out.getvalue(), upright.width, upright.height


def send_to_roboflow(photo_id: str, factory: sessionmaker[Session]) -> None:
    """Background task: upload a saved photo to Roboflow, then keep only its boxes here. A failed
    upload keeps the photo, so the export can still send it."""
    with factory() as session:
        row = session.get(TrainingPhotoRow, photo_id)
        if row is None or row.image is None:  # deleted, or already sent
            return
        image_id = roboflow.upload(get_settings(), row.id, row.image, row.labels)
        if image_id:
            row.roboflow_id, row.image, row.sent_at = image_id, None, datetime.now(UTC)
            session.commit()


@router.post("/photos", response_model=TrainingPhotoSaved, status_code=201)
async def save_training_photo(
    session: SessionDep,
    user_id: UserDep,
    factory: FactoryDep,
    background: BackgroundTasks,
    image: UploadFile = File(...),
    labels: str = Form(...),
    detected: str = Form("[]"),
) -> TrainingPhotoSaved:
    """Keep a checked haul photo. `labels` are the boxes after the user's fixes and `detected`
    the detector's own, both JSON lists of TrainingBox. Refused (403) while sharing is off.
    With ROBOFLOW_API_KEY set, it also goes to Roboflow after the response."""
    if not _sharing(session, user_id):
        raise HTTPException(status_code=403, detail="Sharing photos for training is turned off")
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="Upload a photo")
    final, found = _boxes(labels, "labels"), _boxes(detected, "detected")
    data = await image.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="That photo is too big")
    try:
        jpeg, width, height = await run_in_threadpool(_reencode, data)
    except (UnidentifiedImageError, OSError) as err:
        raise HTTPException(status_code=415, detail="That photo couldn't be opened") from err

    row = TrainingPhotoRow(
        user_id=user_id, image=jpeg, width=width, height=height, labels=final, detected=found
    )
    session.add(row)
    session.commit()
    if roboflow.enabled(get_settings()):
        background.add_task(send_to_roboflow, row.id, factory)
    return TrainingPhotoSaved(id=row.id)


@router.delete("/photos", response_model=TrainingSettings)
def delete_training_photos(session: SessionDep, user_id: UserDep) -> TrainingSettings:
    """Delete every photo this user shared. It can't be undone. Photos already sent to the team's
    Roboflow project stay there until the team removes them (the app says so)."""
    session.execute(delete(TrainingPhotoRow).where(TrainingPhotoRow.user_id == user_id))
    session.commit()
    return _settings(session, user_id)
