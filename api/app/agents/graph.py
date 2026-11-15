"""Planning loop: pantry -> meal planner (LLM) -> critic (rules) -> back to planner if rejected.

See the architecture diagram in the proposal. The planner is the only LLM step here; the critic
checks ingredients and allergens in code, not in the prompt.
"""

import json
from datetime import date
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError

from app.agents.critic_rules import check_plan, first_clash, in_pantry
from app.llm.router import get_llm
from app.models import ChipVariant, Meal, MealPlan, MealUse
from app.services.mealdb import Recipe, areas_for, find_recipes

MAX_REVISIONS = 3
PLAN_DAYS = 7
MAX_PROMPT_ITEMS = 40  # keeps the prompt small for the local Ollama model
MAX_RECIPE_INGREDIENTS = 12  # per recipe in the prompt
MAX_PROMPT_RECIPES = 8
MAX_STEPS = 12  # per meal, so one odd recipe can't fill the screen


class LLMUnavailableError(RuntimeError):
    """No LLM provider could be reached (no usable key, rate limited, Ollama not running)."""


class PlanState(TypedDict, total=False):
    pantry: list[dict]
    restrictions: list[str]
    cuisines: list[str]
    recipes: list[Recipe]
    plan: MealPlan | None
    problems: list[str]
    reply_error: str | None  # why the last LLM reply couldn't be read, so the retry can fix it
    revisions: int


# --- What the LLM must return. The app-facing MealPlan is built from this in code. ---


class DraftMeal(BaseModel):
    when: str
    title: str
    ingredients: list[str]
    uses: list[str] = []  # pantry item names this meal uses up
    recipe_id: str | None = None  # set when the meal is built from one of the offered recipes
    steps: list[str] = []  # short method, used when the meal isn't from an offered recipe


class DraftPlan(BaseModel):
    meals: list[DraftMeal]
    extras: list[str] = []


# --- Helpers ---


def days_left(item: dict, today: date) -> int | None:
    best_before = item.get("best_before")
    if best_before is None:
        return None
    if isinstance(best_before, str):
        best_before = date.fromisoformat(best_before)
    return (best_before - today).days


def chip_variant(days: int | None) -> ChipVariant:
    """Same thresholds as web/src/lib/expiry.js."""
    if days is None:
        return "neutral"
    if days <= 2:
        return "urgent"
    if days <= 4:
        return "soon"
    return "fresh"


def rank_by_expiry(pantry: list[dict], today: date) -> list[dict]:
    """Soonest best-before first; items with no date go last."""

    def key(item: dict) -> tuple[bool, int]:
        days = days_left(item, today)
        return (days is None, days or 0)

    return sorted(pantry, key=key)


def _short_name(name: str) -> str:
    """'Spinach, bagged' -> 'Spinach' for the chip label."""
    return name.split(",")[0].strip()


def _use_chip(item: dict, today: date) -> MealUse:
    days = days_left(item, today)
    label = _short_name(item["name"])
    if days is not None:
        label += f" · {_days_label(days)}"
    return MealUse(label=label, variant=chip_variant(days))


def _days_label(days: int) -> str:
    """Same wording as expiryLabel in web/src/lib/expiry.js."""
    if days < 0:
        return "Past date"
    if days == 0:
        return "Today"
    return "1 day" if days == 1 else f"{days} days"


def _find_item(name: str, pantry: list[dict]) -> dict | None:
    wanted = name.strip().lower()
    return next((item for item in pantry if item["name"].strip().lower() == wanted), None)


def _parse_json(text: str) -> dict:
    """Pull the JSON object out of a reply, even if the model wrapped it in ``` or chatter."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("reply contained no JSON object")
    return json.loads(text[start : end + 1])


def build_prompt(
    ranked: list[dict],
    restrictions: list[str],
    problems: list[str],
    today: date,
    recipes: list[Recipe] | None = None,
    cuisines: list[str] | None = None,
) -> str:
    lines = []
    for item in ranked[:MAX_PROMPT_ITEMS]:
        days = days_left(item, today)
        when = "no date" if days is None else f"{days} days left"
        lines.append(f"- {item['name']} ({item['storage']}, {when})")
    pantry_list = "\n".join(lines)

    prompt = f"""You are a meal planner that helps a household waste less food.
Plan {PLAN_DAYS} days of dinners, starting tonight. Use the items with the fewest days left first.

Pantry, soonest-expiring first:
{pantry_list}

Rules:
- Every ingredient must be either a pantry item (use its exact name) or listed in "extras".
- Keep "extras" short: only things the household must buy.
- "uses" lists the pantry item names (exact) that the meal uses up.
- "when" looks like "Tonight · Dinner" or "Thu · Dinner".
"""
    if restrictions:
        prompt += f"- Never use anything containing: {', '.join(restrictions)}.\n"
    if cuisines:
        prompt += (
            f"- The household likes {', '.join(cuisines)} food. Prefer those styles when they "
            "still use up the expiring items.\n"
        )
    if recipes:
        prompt += (
            "\nRecipes from TheMealDB that already fit the household's allergies and diet, "
            "best match first. Build the plan from these first, adapting them to the pantry, "
            'and set "recipe_id" to the id in brackets. Only invent a meal (no "recipe_id") '
            "when none of them fit:\n"
        )
        for rec in recipes:
            shown = ", ".join(rec.ingredients[:MAX_RECIPE_INGREDIENTS])
            style = f", {rec.area}" if rec.area else ""
            prompt += f"- [{rec.id}] {rec.title}{style}: {shown}\n"
    if problems:
        prompt += "\nYour last plan was rejected. Fix these problems:\n"
        prompt += "\n".join(f"- {p}" for p in problems) + "\n"

    prompt += """
Reply with JSON only, no other text, in exactly this shape:
{"meals": [{"when": "...", "title": "...", "ingredients": ["..."], "uses": ["..."],
            "recipe_id": "..." or null, "steps": ["..."]}],
 "extras": ["..."]}
"steps" is 3 to 6 short cooking steps. Leave it [] when "recipe_id" is set."""
    return prompt


def to_meal_plan(
    draft: DraftPlan, pantry: list[dict], today: date, recipes: list[Recipe] | None = None
) -> MealPlan:
    """Turn the LLM's draft into the app's MealPlan.

    Day counts and chip colours come from the pantry data, never from the LLM. A recipe id the LLM
    made up (not one we offered) is dropped, so a meal never shows another dish's photo.
    """
    offered = {rec.id: rec for rec in recipes or []}
    pantry_names = [item["name"] for item in pantry]
    meals = []
    used_ids: set[str] = set()
    for i, draft_meal in enumerate(draft.meals, start=1):
        uses = []
        for name in draft_meal.uses:
            item = _find_item(name, pantry)
            if item is not None:
                uses.append(_use_chip(item, today))
                used_ids.add(item["id"])
        source = offered.get(draft_meal.recipe_id or "")
        # TheMealDB's own method beats the LLM's summary when the meal is built from a recipe.
        steps = list(source.steps) if source and source.steps else draft_meal.steps
        meals.append(
            Meal(
                id=f"meal{i}",
                when=draft_meal.when,
                title=draft_meal.title,
                uses=uses,
                ingredients=draft_meal.ingredients,
                recipe_id=source.id if source else None,
                image=(source.image or None) if source else None,
                recipe_url=source.url if source else None,
                have=[x for x in draft_meal.ingredients if in_pantry(x, pantry_names)],
                need=[x for x in draft_meal.ingredients if not in_pantry(x, pantry_names)],
                steps=steps[:MAX_STEPS],
            )
        )

    expiring = [i for i in pantry if (d := days_left(i, today)) is not None and d <= PLAN_DAYS]
    used_expiring = sum(1 for item in expiring if item["id"] in used_ids)
    if expiring:
        summary = f"Uses {used_expiring} of the {len(expiring)} items expiring this week"
    else:
        summary = f"{len(meals)} meals from what you have"
    return MealPlan(summary=summary, meals=meals, extras=draft.extras)


# --- Graph nodes ---


def planner(state: PlanState) -> PlanState:
    """Rank items by days to expiry, then ask the LLM for a plan that uses the soonest first.

    TheMealDB recipes (found once in run_planner) are offered as ideas, the user's cuisines as
    styles to prefer. Restrictions are listed in the prompt, but the critic is what enforces them.
    """
    today = date.today()
    pantry = state.get("pantry", [])
    ranked = rank_by_expiry(pantry, today)
    prompt = build_prompt(
        ranked,
        state.get("restrictions", []),
        state.get("problems", []),
        today,
        state.get("recipes", []),
        state.get("cuisines", []),
    )
    revisions = state.get("revisions", 0) + 1

    llm = get_llm()
    try:
        reply = llm.invoke(prompt)
    except Exception as err:  # every provider failed; the router already tried the fallbacks
        raise LLMUnavailableError(f"{type(err).__name__}: {err}") from err

    try:
        # .text joins the text blocks and skips Gemma's reasoning ("thinking") blocks.
        draft = DraftPlan.model_validate(_parse_json(reply.text))
    except (ValueError, ValidationError) as err:
        # Bad JSON or the wrong shape: hand back an empty plan so the critic sends it round again,
        # with the reason, so the next prompt can tell the model what to fix.
        empty = MealPlan(summary="Couldn't make a plan this time", meals=[])
        reason = " ".join(str(err).split())[:300]
        return {
            "plan": empty,
            "revisions": revisions,
            "reply_error": f"your reply wasn't JSON in the required shape ({reason})",
        }

    plan = to_meal_plan(draft, pantry, today, state.get("recipes", []))
    return {"plan": plan, "revisions": revisions, "reply_error": None}


def critic(state: PlanState) -> PlanState:
    """Check ingredients and allergens in code. Any problems send the plan back to the planner."""
    plan = state["plan"]
    names = [item["name"] for item in state.get("pantry", [])]
    problems = check_plan(plan, names, state.get("restrictions", []))
    if not plan.meals:
        problems.insert(0, state.get("reply_error") or "the plan has no meals")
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


def suitable_recipes(
    recipes: list[Recipe], restrictions: list[str] | None, cuisines: list[str] | None
) -> list[Recipe]:
    """Recipes worth offering the LLM, in priority order:

    1. Allergies: a recipe with any of them is removed.
    2. Diets: a recipe that breaks one is removed.
    3. Cuisines: recipes from the user's favourite cuisines come first.
    4. Then the best pantry match (the order find_recipes gave), as the sort is stable.

    The filters are plain code, like the critic, so the LLM never sees a recipe it mustn't use.
    `restrictions` lists allergies before diets (see restrictions_for), and both remove a recipe.
    """
    fits = [
        rec
        for rec in recipes
        if first_clash([rec.title, *rec.ingredients], restrictions or []) is None
    ]
    liked = {area.lower() for area in areas_for(cuisines or [])}
    fits.sort(key=lambda rec: rec.area.strip().lower() not in liked)
    return fits[:MAX_PROMPT_RECIPES]


def run_planner(
    pantry: list[dict],
    restrictions: list[str] | None = None,
    cuisines: list[str] | None = None,
) -> MealPlan:
    if not pantry:  # nothing to plan with, so don't spend an LLM call
        return MealPlan(summary="Add food to your pantry to get a meal plan", meals=[])
    # Fetch recipes once, not on every retry. No internet means no recipes, not an error.
    ranked_names = [item["name"] for item in rank_by_expiry(pantry, date.today())]
    recipes = suitable_recipes(
        find_recipes(ranked_names, cuisines=cuisines or [], limit=MAX_PROMPT_RECIPES * 2),
        restrictions,
        cuisines,
    )
    result = _graph.invoke(
        {
            "pantry": pantry,
            "restrictions": restrictions or [],
            "cuisines": cuisines or [],
            "recipes": recipes,
            "revisions": 0,
        }
    )
    return result["plan"]
