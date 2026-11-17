import logging

from fastapi import APIRouter, HTTPException, status

from app.agents.critic_rules import restrictions_for
from app.agents.graph import LLMUnavailableError, run_planner
from app.auth import UserDep
from app.models import MealPlan, PantryItem
from app.routers.me import load_household_preferences, load_meal_schedule, load_shopping
from app.routers.pantry import SessionDep, list_pantry

router = APIRouter(prefix="/plan", tags=["plan"])
logger = logging.getLogger(__name__)


@router.get("", response_model=MealPlan)
def get_plan(session: SessionDep, user_id: UserDep) -> MealPlan:
    """Run the planner -> critic loop over the user's pantry, keeping to the preferences of
    everyone in the household, the meals they want planned (see /me/meal-schedule) and
    their next shopping trip (see /me/shopping)."""
    rows = list_pantry(session, user_id)
    pantry = [PantryItem.model_validate(row).model_dump() for row in rows]
    preferences = load_household_preferences(session, user_id)
    shopping = load_shopping(session, user_id)
    schedule = load_meal_schedule(session, user_id)
    try:
        return run_planner(
            pantry=pantry,
            restrictions=restrictions_for(preferences),
            cuisines=list(preferences.cuisines),
            shopping_on=shopping.next_trip,
            plan_with_groceries=shopping.plan_with_groceries,
            schedule=schedule.days,
            out_of_staples=shopping.out_of_staples or [],
        )
    except LLMUnavailableError as err:
        # The cause is for whoever runs the server, not for the person asking for a plan.
        logger.warning(
            "No LLM provider could be reached. Check the keys in api/.env (and start the API "
            "from inside api/), or start Ollama. Cause: %s",
            err,
        )
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Couldn't make a meal plan right now. Try again in a minute.",
        ) from err
