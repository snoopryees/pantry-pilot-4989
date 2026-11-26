import logging
from datetime import date

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import UnidentifiedImageError

from app.auth import UserDep
from app.models import HaulItem, HaulRequest, HaulResult, HaulVisionResult
from app.services import haul_vision
from app.services.haul import Found, group_detections

log = logging.getLogger(__name__)

router = APIRouter(prefix="/hauls", tags=["hauls"])

MAX_PHOTO_BYTES = 15 * 1024 * 1024  # a full-size phone photo is a few MB


@router.post("", response_model=HaulResult)
def lookup_haul(_user_id: UserDep, body: HaulRequest) -> HaulResult:
    """What was found in a haul photo -> pantry items with best-before dates.

    Only labels are sent, never the photo. Labels that aren't food are left out.
    """
    found = [Found(d.id, d.label, d.confidence) for d in body.detections]
    items = [
        HaulItem(
            id=f"l{i}",
            name=group.name,
            storage=group.storage,
            best_before=group.best_before,
            confidence=group.confidence,
            count=group.count,
            detection_ids=group.detection_ids,
        )
        for i, group in enumerate(group_detections(found, date.today()), start=1)
    ]
    return HaulResult(items=items)


@router.post("/identify", response_model=HaulVisionResult)
async def identify_haul(_user_id: UserDep, image: UploadFile = File(...)) -> HaulVisionResult:
    """The fallback when the in-browser detector finds nothing: Gemini looks at the photo.

    The photo is shrunk and stripped of metadata, sent to Gemini and not kept. 503 when no
    Gemini key is set or Gemini can't be reached, so the app says nothing was found.
    """
    data = await image.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="That photo is too large")
    try:
        jpeg = await run_in_threadpool(haul_vision.shrink, data)
    except (UnidentifiedImageError, OSError) as err:
        raise HTTPException(status_code=415, detail="That photo couldn't be opened") from err
    try:
        found = await run_in_threadpool(haul_vision.identify, jpeg)
    except haul_vision.VisionUnavailable as err:
        raise HTTPException(status_code=503, detail=str(err)) from err
    except Exception as err:  # the provider's own errors: quota, timeout, outage
        log.warning("Gemini couldn't look at a haul photo: %s", err)
        raise HTTPException(status_code=503, detail="Gemini couldn't look at the photo") from err
    return HaulVisionResult(detections=found)
