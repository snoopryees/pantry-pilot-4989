from fastapi import APIRouter

from app.agents.graph import run_planner
from app.auth import UserDep
from app.models import MealPlan, PantryItem
from app.routers.pantry import SessionDep, list_pantry

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("", response_model=MealPlan)
def get_plan(session: SessionDep, user_id: UserDep) -> MealPlan:
    """Run the planner -> critic loop over the user's pantry."""
    rows = list_pantry(session, user_id)
    pantry = [PantryItem.model_validate(row).model_dump() for row in rows]
    return run_planner(pantry=pantry)
