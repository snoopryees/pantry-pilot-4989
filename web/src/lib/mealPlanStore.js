// The meals a user accepted from the swipe deck, kept in this browser so the Meals tab doesn't
// ask the AI again (slow) every time it opens. One saved plan per signed-in user.
// Not synced between devices: "Get new suggestions" makes a fresh plan.

const PREFIX = 'pantrypilot.mealPlan.v1:'

const keyFor = (userKey) => `${PREFIX}${userKey ?? 'me'}`

// The shopping date is a local Date in the app. Stored as 'YYYY-MM-DD' so it can't shift a day
// in time zones ahead of UTC (JSON would store the UTC time of local midnight).
function dayString(date) {
  if (!(date instanceof Date)) return date ?? null
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function localDay(value) {
  if (typeof value !== 'string') return null
  const [year, month, day] = value.slice(0, 10).split('-').map(Number)
  return year ? new Date(year, month - 1, day) : null
}

/** The saved plan, or null. Storage can be missing or full (private mode), so never throw. */
export function loadPlan(userKey) {
  try {
    const raw = localStorage.getItem(keyFor(userKey))
    if (!raw) return null
    const plan = JSON.parse(raw)
    if (!Array.isArray(plan?.meals)) return null
    return { ...plan, shoppingOn: localDay(plan.shoppingOn) }
  } catch {
    return null
  }
}

export function savePlan(userKey, plan) {
  try {
    localStorage.setItem(
      keyFor(userKey),
      JSON.stringify({ ...plan, shoppingOn: dayString(plan.shoppingOn) }),
    )
  } catch {
    // Not saved: the plan still shows, it just won't be there after a reload.
  }
}

export function clearPlan(userKey) {
  try {
    localStorage.removeItem(keyFor(userKey))
  } catch {
    // Nothing to clear.
  }
}

/**
 * The plan to show after the swipe deck: only the accepted meals, and the groceries minus those
 * only a skipped meal needed. Groceries for no meal in particular stay. Meals without an
 * ingredient list (old mock data) keep every grocery.
 */
export function keepAccepted(plan, accepted) {
  const keptIds = new Set(accepted.map((meal) => meal.id))
  const skipped = (plan.meals ?? []).filter((meal) => !keptIds.has(meal.id))
  const lacksIngredients = [...accepted, ...skipped].some((meal) => !meal.ingredients?.length)
  const ingredientsOf = (meals) =>
    meals
      .flatMap((meal) => meal.ingredients ?? [])
      .filter(Boolean)
      .map((n) => n.toLowerCase())
  const keptNeeds = ingredientsOf(accepted)
  const skippedNeeds = ingredientsOf(skipped)
  const matches = (name, needs) => {
    const e = name.toLowerCase()
    return needs.some((need) => need.includes(e) || e.includes(need))
  }
  const needed = (name) =>
    lacksIngredients || matches(name, keptNeeds) || !matches(name, skippedNeeds)
  const extras = (plan.extras ?? []).filter(needed)
  const next = { ...plan, meals: accepted, extras, moreDays: 0 }
  if (plan.groceryList) next.groceryList = plan.groceryList.filter((g) => needed(g.name))
  return next
}
