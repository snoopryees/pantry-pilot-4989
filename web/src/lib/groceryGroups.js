import { sameFood } from './mealPlanStore'

const MEAL_ORDER = ['breakfast', 'lunch', 'dinner']

/**
 * The grocery list arranged by meal: each planned meal (soonest first) with the ingredients it
 * still needs (`meal.need`), so you can see what each purchase is for. An ingredient two meals
 * need is listed once, under the first, with the later meals in `alsoFor`; the later meal lists
 * it in `shared` instead of repeating it. Groceries no meal names (the AI's extras, or a plan
 * saved before meals had `need`) come last in `other`, in the API's ranked order.
 *
 * Returns { groups: [{ meal, items: [{ name, beforeTrip, alsoFor: [meal] }], shared: [name] }],
 * other: [grocery] }.
 */
export function groceryGroups(plan) {
  const groceries = plan.groceryList?.length
    ? plan.groceryList
    : (plan.extras ?? []).map((name) => ({ name, helpsUse: [] }))
  const meals = [...(plan.meals ?? [])].sort(
    (a, b) =>
      (a.day ?? 0) - (b.day ?? 0) || MEAL_ORDER.indexOf(a.meal) - MEAL_ORDER.indexOf(b.meal),
  )
  const listed = []
  const groups = []
  for (const meal of meals) {
    const items = []
    const shared = []
    for (const name of meal.need ?? []) {
      const already = listed.find((item) => sameFood(item.name, name))
      if (already) {
        if (!already.alsoFor.includes(meal)) already.alsoFor.push(meal)
        if (!shared.includes(already.name)) shared.push(already.name)
        continue
      }
      const grocery = groceries.find((g) => sameFood(g.name, name))
      const item = { name: grocery?.name ?? name, beforeTrip: Boolean(grocery?.beforeTrip) }
      item.alsoFor = []
      listed.push(item)
      items.push(item)
    }
    if (items.length || shared.length) groups.push({ meal, items, shared })
  }
  const other = groceries.filter((g) => !listed.some((item) => sameFood(item.name, g.name)))
  return { groups, other }
}
