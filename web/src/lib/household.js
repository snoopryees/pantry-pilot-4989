import { ALLERGIES, DIETS } from '../data/preferences'
import { clearPlan, clearSuggestions } from './mealPlanStore'

const labelOf = (options, value) => options.find((o) => o.value === value)?.label ?? value

/** "Peanuts, kiwi · Vegetarian", or a note that there's nothing to keep out. */
export function rulesSummary(person) {
  const allergies = [
    ...person.allergies.map((a) => labelOf(ALLERGIES, a)),
    // Custom allergies are saved in lower case; capitalize them like the built-in labels.
    ...person.customAllergies.map((a) => a.charAt(0).toUpperCase() + a.slice(1)),
  ]
  const diets = person.diets.map((d) => labelOf(DIETS, d))
  const parts = [allergies.join(', '), diets.join(', ')].filter(Boolean)
  return parts.length ? parts.join(' · ') : 'No allergies or diet'
}

/**
 * Forget this user's meal plan and suggestions, so the Meals tab asks the planner again. Used
 * after a change the plan depends on (someone's allergies or diet, the shopping trip).
 */
export function forgetPlan(session) {
  const userKey = session?.user?.id ?? session?.user?.email
  clearPlan(userKey)
  clearSuggestions(userKey)
}
