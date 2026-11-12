from fastapi import APIRouter, HTTPException, status

from app.agents.critic_rules import restrictions_for
from app.agents.graph import LLMUnavailableError, run_planner
from app.auth import UserDep
from app.models import MealPlan, PantryItem
from app.routers.me import load_preferences
from app.routers.pantry import SessionDep, list_pantry

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("", response_model=MealPlan)
def get_plan(session: SessionDep, user_id: UserDep) -> MealPlan:
    """Run the planner -> critic loop over the user's pantry, keeping to their preferences."""
    rows = list_pantry(session, user_id)
    pantry = [PantryItem.model_validate(row).model_dump() for row in rows]
    preferences = load_preferences(session, user_id)
    try:
        return run_planner(
            pantry=pantry,
            restrictions=restrictions_for(preferences),
            cuisines=list(preferences.cuisines),
        )
    except LLMUnavailableError as err:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "No AI provider could be reached. Check the keys in api/.env "
                f"(and start the API from inside api/), or start Ollama. Cause: {err}"
            ),
        ) from err
