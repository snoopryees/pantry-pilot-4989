"""Planning loop: pantry -> meal planner (LLM) -> critic (rules) -> back to planner if rejected.

See the architecture diagram in the proposal. The planner is the only LLM step here; the critic
checks ingredients and allergens in code, not in the prompt.
"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.critic_rules import check_plan
from app.models import Meal, MealPlan, MealUse

MAX_REVISIONS = 3


class PlanState(TypedDict, total=False):
    pantry: list[dict]
    restrictions: list[str]
    cuisines: list[str]
    plan: MealPlan | None
    problems: list[str]
    revisions: int


def planner(state: PlanState) -> PlanState:
    """TODO: rank items by days to expiry, then ask the LLM (app.llm.router.get_llm) for a 7-day
    plan that uses the soonest-expiring items first, with recipes from TheMealDB / RecipeNLG.

    The prompt should list state["restrictions"] (allergies and diets) as foods to never use, and
    state["cuisines"] as styles to prefer when they still use up expiring food. The critic, not the
    prompt, is what enforces the restrictions."""
    plan = MealPlan(
        summary="Uses 9 of the 11 items expiring this week",
        meals=[
            Meal(
                id="meal1",
                when="Tonight · Dinner",
                title="Spinach & chicken stir-fry",
                uses=[
                    MealUse(label="Spinach · 1 day", variant="urgent"),
                    MealUse(label="Chicken · 2 days", variant="urgent"),
                ],
                ingredients=["spinach", "chicken thigh", "soy sauce"],
            ),
        ],
        more_days=6,
        extras=["soy sauce", "oats"],
    )
    return {"plan": plan, "revisions": state.get("revisions", 0) + 1}


def critic(state: PlanState) -> PlanState:
    """Check ingredients and allergens in code. Any problems send the plan back to the planner."""
    plan = state["plan"]
    names = [item["name"] for item in state.get("pantry", [])]
    problems = check_plan(plan, names, state.get("restrictions", []))
    if problems:
        plan.critic = f"Could not confirm this plan: {'; '.join(problems[:3])}"
    elif state.get("restrictions"):
        plan.critic = (
            "Checked: every ingredient is in your pantry or list, "
            "and none match your allergies or diet."
        )
    else:
        plan.critic = "Checked: every ingredient is in your pantry or list."
    return {"problems": problems, "plan": plan}


def route_after_critic(state: PlanState) -> str:
    if state.get("problems") and state.get("revisions", 0) < MAX_REVISIONS:
        return "planner"
    return END


def build_graph():
    graph = StateGraph(PlanState)
    graph.add_node("planner", planner)
    graph.add_node("critic", critic)
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "critic")
    graph.add_conditional_edges("critic", route_after_critic, ["planner", END])
    return graph.compile()


_graph = build_graph()


def run_planner(
    pantry: list[dict],
    restrictions: list[str] | None = None,
    cuisines: list[str] | None = None,
) -> MealPlan:
    result = _graph.invoke(
        {
            "pantry": pantry,
            "restrictions": restrictions or [],
            "cuisines": cuisines or [],
            "revisions": 0,
        }
    )
    return result["plan"]
