from datetime import date, timedelta

from fastapi import APIRouter

from app.models import PantryItem

router = APIRouter(prefix="/pantry", tags=["pantry"])


@router.get("", response_model=list[PantryItem])
def list_pantry() -> list[PantryItem]:
    """TODO: read from the pantry database (long-term memory) instead of this stub."""
    today = date.today()
    return [
        PantryItem(
            id="spinach",
            name="Spinach, bagged",
            storage="fridge",
            best_before=today + timedelta(days=1),
            note="bought Oct 18",
            source="upc",
        ),
        PantryItem(
            id="chicken",
            name="Chicken thighs",
            storage="fridge",
            best_before=today + timedelta(days=2),
            note="package date Oct 23",
            source="manual",
        ),
    ]
