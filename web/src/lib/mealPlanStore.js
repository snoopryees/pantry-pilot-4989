// The meals a user accepted from the swipe deck, kept in this browser so the Meals tab doesn't
// ask the AI again (slow) every time it opens. One saved plan per signed-in user.
// Not synced between devices: "Get new suggestions" makes a fresh plan.
//
// A plan is saved with the day it was made (`madeOn`). Opened on a later day it is rolled forward
// (see rollForward): past meals drop off, and the day labels and days-left chips are worked out
// again for today, so a Monday plan doesn't still say "Tonight" on Thursday.
//
// Suggestions still being swiped are kept too, for the same day only, so leaving the Meals tab
// half way through the deck doesn't ask the AI again.

import { daysUntil, expiryLabel, expiryVariant } from './expiry'

const PLAN_PREFIX = 'pantrypilot.mealPlan.v1:'
const SUGGESTIONS_PREFIX = 'pantrypilot.suggestions.v1:'

const keyFor = (prefix, userKey) => `${prefix}${userKey ?? 'me'}`

// Dates are local Dates in the app. Stored as 'YYYY-MM-DD' so they can't shift a day in time
// zones ahead of UTC (JSON would store the UTC time of local midnight).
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

function read(key) {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return null
    const plan = JSON.parse(raw)
    if (!Array.isArray(plan?.meals)) return null
    return { ...plan, shoppingOn: localDay(plan.shoppingOn), madeOn: localDay(plan.madeOn) }
  } catch {
    return null
  }
}

function write(key, plan, today) {
  try {
    localStorage.setItem(
      key,
      JSON.stringify({
        ...plan,
        shoppingOn: dayString(plan.shoppingOn),
        madeOn: dayString(plan.madeOn ?? today),
      }),
    )
  } catch {
    // Not saved: the plan still shows, it just won't be there after a reload.
  }
}

function remove(key) {
  try {
    localStorage.removeItem(key)
  } catch {
    // Nothing to clear.
  }
}

const MEAL_NAMES = { breakfast: 'Breakfast', lunch: 'Lunch', dinner: 'Dinner' }

/** Same wording as meal_label in api/app/agents/graph.py. Plans saved before `meal` are dinners. */
export function mealLabel(day, today = new Date(), meal = 'dinner') {
  const name = MEAL_NAMES[meal] ?? 'Dinner'
  if (day === 0) return meal === 'dinner' ? 'Tonight · Dinner' : `Today · ${name}`
  const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() + day)
  return `${date.toLocaleDateString('en-US', { weekday: 'short' })} · ${name}`
}

/**
 * The plan as it stands `today`: meals for days already gone are dropped, the rest move up and
 * get new day labels, and each chip's days left counts down. Chips from an API that didn't send
 * `daysLeft` keep their label. A plan made today (or saved before `madeOn` existed) is unchanged.
 */
export function rollForward(plan, today = new Date()) {
  const elapsed = plan.madeOn ? daysUntil(today, plan.madeOn) : 0
  if (elapsed <= 0) return plan
  const meals = plan.meals
    .filter((meal) => (meal.day ?? 0) >= elapsed)
    .map((meal) => {
      const day = (meal.day ?? 0) - elapsed
      const uses = (meal.uses ?? []).map((use) => {
        if (use.daysLeft == null) return use
        const daysLeft = use.daysLeft - elapsed
        const name = use.label.split(' · ')[0]
        return {
          ...use,
          daysLeft,
          label: `${name} · ${expiryLabel(daysLeft)}`,
          variant: expiryVariant(daysLeft),
        }
      })
      return { ...meal, day, when: mealLabel(day, today, meal.meal), uses }
    })
  return { ...plan, meals, madeOn: today }
}

/**
 * The saved plan rolled forward to today, or null if there is none or every meal in it is past.
 * Storage can be missing or full (private mode), so never throw.
 */
export function loadPlan(userKey, today = new Date()) {
  const saved = read(keyFor(PLAN_PREFIX, userKey))
  if (!saved) return null
  const plan = rollForward(saved, today)
  return plan.meals.length ? plan : null
}

export function savePlan(userKey, plan, today = new Date()) {
  write(keyFor(PLAN_PREFIX, userKey), plan, today)
}

export function clearPlan(userKey) {
  remove(keyFor(PLAN_PREFIX, userKey))
}

/** Suggestions still being swiped, if they were made today. */
export function loadSuggestions(userKey, today = new Date()) {
  const saved = read(keyFor(SUGGESTIONS_PREFIX, userKey))
  if (!saved?.meals.length || !saved.madeOn || daysUntil(today, saved.madeOn) !== 0) return null
  return saved
}

export function saveSuggestions(userKey, plan, today = new Date()) {
  write(keyFor(SUGGESTIONS_PREFIX, userKey), plan, today)
}

export function clearSuggestions(userKey) {
  remove(keyFor(SUGGESTIONS_PREFIX, userKey))
}

const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Whether `part` appears in `whole` as whole words, allowing a plural: "egg" in "2 eggs", not in "eggplant". */
/** Whether two grocery names are the same food: one's words are in the other's ("lemon", "lemons"). */
export function sameFood(a, b) {
  const x = a.toLowerCase()
  const y = b.toLowerCase()
  return containsWords(x, y) || containsWords(y, x)
}

function containsWords(whole, part) {
  return new RegExp(`\\b${escape(part)}(e?s)?\\b`).test(whole)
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
  // Alternatives that weren't chosen count as skipped, so their groceries go too.
  const unchosen = (plan.meals ?? [])
    .flatMap((meal) => meal.alternatives ?? [])
    .filter((alternative) => !keptIds.has(alternative.id))
  const keptNeeds = ingredientsOf(accepted)
  const skippedNeeds = ingredientsOf([...skipped, ...unchosen])
  const matches = (name, needs) => {
    const grocery = name.toLowerCase()
    return needs.some((need) => containsWords(need, grocery) || containsWords(grocery, need))
  }
  const needed = (name) =>
    lacksIngredients || matches(name, keptNeeds) || !matches(name, skippedNeeds)
  const extras = (plan.extras ?? []).filter(needed)
  const groceryList = plan.groceryList?.filter((g) => needed(g.name))
  // An alternative chosen in the deck (a meal that wasn't in the plan) brings what it needs:
  // the API only listed the groceries for the meals it planned.
  const planned = new Set((plan.meals ?? []).map((meal) => meal.id))
  for (const meal of accepted) {
    if (planned.has(meal.id)) continue
    // Before the shopping trip, what it needs is a top-up to buy first.
    const beforeTrip = Boolean(plan.shoppingOn) && !meal.afterShopping
    for (const name of meal.need ?? []) {
      const listed = extras.map((n) => n.toLowerCase())
      if (matches(name, listed)) continue
      extras.push(name)
      groceryList?.push({ name, helpsUse: meal.uses ?? [], beforeTrip })
    }
  }
  const meals = accepted.map((meal) => {
    const kept = { ...meal }
    delete kept.alternatives // only needed while choosing
    delete kept.alternativeFor
    return kept
  })
  const next = { ...plan, meals, extras, moreDays: 0 }
  if (groceryList) next.groceryList = groceryList
  return next
}
