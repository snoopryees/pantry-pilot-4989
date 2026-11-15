// The meals a user accepted from the swipe deck, kept in this browser so the Meals tab doesn't
// ask the AI again (slow) every time it opens. One saved plan per signed-in user.
// Not synced between devices: "Get new suggestions" makes a fresh plan.

const PREFIX = 'pantrypilot.mealPlan.v1:'

const keyFor = (userKey) => `${PREFIX}${userKey ?? 'me'}`

/** The saved plan, or null. Storage can be missing or full (private mode), so never throw. */
export function loadPlan(userKey) {
  try {
    const raw = localStorage.getItem(keyFor(userKey))
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function savePlan(userKey, plan) {
  try {
    localStorage.setItem(keyFor(userKey), JSON.stringify(plan))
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
 * The plan to show after the swipe deck: only the accepted meals, and only the extras those
 * meals need. Meals without an ingredient list (old mock data) keep every extra.
 */
export function keepAccepted(plan, accepted) {
  const needs = accepted.flatMap((meal) => meal.ingredients ?? [])
  const lacksIngredients = accepted.some((meal) => !meal.ingredients?.length)
  const extras = (plan.extras ?? []).filter((extra) => {
    if (lacksIngredients) return true
    const e = extra.toLowerCase()
    return needs.some((need) => need.toLowerCase().includes(e) || e.includes(need.toLowerCase()))
  })
  return { ...plan, meals: accepted, extras, moreDays: 0 }
}
