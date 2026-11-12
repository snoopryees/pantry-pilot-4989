"""The signed-in user's food preferences, asked for on first sign-in and editable later."""

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy.orm import Session

from app.auth import UserDep
from app.db import UserPreferencesRow
from app.models import Me, Preferences
from app.routers.pantry import SessionDep

router = APIRouter(prefix="/me", tags=["me"])


def load_preferences(session: Session, user_id: str) -> Preferences:
    """The user's saved preferences, or empty ones if they haven't saved any."""
    row = session.get(UserPreferencesRow, user_id)
    return Preferences.model_validate(row) if row else Preferences()


@router.get("", response_model=Me)
def get_me(session: SessionDep, user_id: UserDep) -> Me:
    row = session.get(UserPreferencesRow, user_id)
    preferences = Preferences.model_validate(row) if row else Preferences()
    return Me(onboarded=row is not None, preferences=preferences)


@router.put("/preferences", response_model=Me)
def save_preferences(body: Preferences, session: SessionDep, user_id: UserDep) -> Me:
    """Replace the user's preferences. Skipping the first-sign-in prompt saves empty lists."""
    row = session.get(UserPreferencesRow, user_id)
    if row is None:
        row = UserPreferencesRow(user_id=user_id)
        session.add(row)
    row.allergies = list(body.allergies)
    row.custom_allergies = list(body.custom_allergies)
    row.diets = list(body.diets)
    row.cuisines = list(body.cuisines)
    row.updated_at = datetime.now(UTC)
    session.commit()
    return Me(onboarded=True, preferences=Preferences.model_validate(row))
