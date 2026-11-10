from fastapi import APIRouter

from app.agents.graph import run_planner
from app.models import MealPlan, PantryItem
from app.routers.pantry import SessionDep, list_pantry

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("", response_model=MealPlan)
def get_plan(session: SessionDep) -> MealPlan:
    """Run the planner -> critic loop over the current pantry."""
    pantry = [PantryItem.model_validate(row).model_dump() for row in list_pantry(session)]
    return run_planner(pantry=pantry)
