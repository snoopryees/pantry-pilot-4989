from fastapi import APIRouter

from app.agents.graph import run_planner
from app.models import MealPlan

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("", response_model=MealPlan)
def get_plan() -> MealPlan:
    """Run the planner -> critic loop over the current pantry."""
    return run_planner(pantry=[])
