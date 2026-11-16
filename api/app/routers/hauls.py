from datetime import date

from fastapi import APIRouter

from app.auth import UserDep
from app.models import HaulItem, HaulRequest, HaulResult
from app.services.haul import Found, group_detections

router = APIRouter(prefix="/hauls", tags=["hauls"])


@router.post("", response_model=HaulResult)
def lookup_haul(_user_id: UserDep, body: HaulRequest) -> HaulResult:
    """What the in-browser detector found in a haul photo -> pantry items with best-before dates.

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
