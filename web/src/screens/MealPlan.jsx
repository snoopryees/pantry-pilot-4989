import { useCallback, useEffect, useState } from 'react'
import { Outlet } from 'react-router'
import { api, AuthError, isoDate } from '../api/client'
import Button from '../components/Button'
import Chip from '../components/Chip'
import MealDetails from '../components/MealDetails'
import { PageHeader, Screen } from '../components/Screen'
import SwipeDeck from '../components/SwipeDeck'
import { mealPlan as demoPlan, shopping as demoShopping } from '../data/mock'
import { useAuth } from '../lib/authContext'
import { formatLongDate, formatShortDate } from '../lib/expiry'
import {
  clearPlan,
  clearSuggestions,
  keepAccepted,
  loadPlan,
  loadSuggestions,
  savePlan,
  saveSuggestions,
} from '../lib/mealPlanStore'

// 06 Meal plan. Child route /meals/check-in renders the check-in sheet on top (07).
//
// Flow: no saved plan → ask the API (the AI planner) → swipe through the suggestions → the
// accepted ones become this week's plan, saved in this browser until "Get new suggestions".
// A saved plan rolls forward each day (past meals drop off); the deck's suggestions are kept
// for the day too, so leaving the tab mid-swipe doesn't ask the AI again.
// Changing the shopping trip saves it and asks for new suggestions, since the plan depends on it.
// `demo` shows the mock plan and saves nothing, for the phone mockup on the landing page.
export default function MealPlan({ demo = false }) {
  const { session } = useAuth()
  const userKey = session?.user?.id ?? session?.user?.email
  const [plan, setPlan] = useState(() => (demo ? demoPlan : loadPlan(userKey)))
  // The API's plan while the deck is open.
  const [suggestions, setSuggestions] = useState(() =>
    demo || plan ? null : loadSuggestions(userKey),
  )
  const [status, setStatus] = useState(plan || suggestions ? 'ready' : 'loading') // loading | ready | error
  const [details, setDetails] = useState(null) // the meal whose recipe sheet is open
  const [shopping, setShopping] = useState(demo ? demoShopping : null)
  const [saveFailed, setSaveFailed] = useState(false)

  const showResult = useCallback(
    (result) => {
      if (!Array.isArray(result?.meals)) throw new Error('Not a meal plan')
      if (result.meals.length) {
        setSuggestions(result)
        saveSuggestions(userKey, result)
      } else setPlan(result) // empty pantry: show the API's message, nothing to swipe
      setStatus('ready')
    },
    [userKey],
  )

  useEffect(() => {
    if (demo) return undefined
    let current = true
    // Only a login error gets to the catch; the app is already on its way to the login screen.
    api
      .getShopping()
      .then((settings) => current && setShopping(settings))
      .catch(() => {})
    return () => {
      current = false
    }
  }, [demo])

  // First visit (or after a reload with no saved plan): ask the planner. Status starts as 'loading'.
  useEffect(() => {
    if (demo || loadPlan(userKey) || loadSuggestions(userKey)) return undefined
    let active = true
    api
      .getPlan()
      .then((result) => active && showResult(result))
      .catch(() => active && setStatus('error'))
    return () => {
      active = false
    }
  }, [demo, userKey, showResult])

  async function suggest() {
    setStatus('loading')
    try {
      showResult(await api.getPlan())
    } catch {
      setStatus('error')
    }
  }

  function finishSwiping(accepted) {
    const chosen = keepAccepted(suggestions, accepted)
    setPlan(chosen)
    setSuggestions(null)
    clearSuggestions(userKey)
    if (accepted.length) savePlan(userKey, chosen)
    else clearPlan(userKey)
  }

  function remove(mealId) {
    const meals = plan.meals.filter((meal) => meal.id !== mealId)
    const next = keepAccepted(plan, meals)
    setPlan(next)
    if (meals.length) savePlan(userKey, next)
    else clearPlan(userKey)
  }

  function startOver() {
    clearPlan(userKey)
    clearSuggestions(userKey)
    setPlan(null)
    suggest()
  }

  // Shows the change at once, then saves it and replans. A failed save puts it back.
  async function updateShopping(changes, save) {
    const previous = shopping
    setShopping({ ...shopping, ...changes })
    setSaveFailed(false)
    if (demo) return
    try {
      setShopping(await save())
      startOver()
    } catch (err) {
      if (err instanceof AuthError) return
      setShopping(previous)
      setSaveFailed(true)
    }
  }

  const changeShopping = (changes) =>
    updateShopping(changes, () => api.saveShopping({ ...shopping, ...changes }))
  const markShopped = () =>
    updateShopping({ shoppingOn: null, lastTrip: new Date() }, () => api.markShopped())

  return (
    <Screen withTabBar>
      <PageHeader title="This week" subtitle={subtitle(plan, status)} />

      <ShoppingTrip
        shopping={shopping}
        onChange={changeShopping}
        onShopped={markShopped}
        saveFailed={saveFailed}
      />

      <div className="mt-4">
        {status === 'loading' && <Planning />}
        {status === 'error' && <PlanError onRetry={suggest} />}

        {status === 'ready' && plan && (
          <PlanBody
            plan={plan}
            demo={demo}
            onOpen={setDetails}
            onRemove={remove}
            onStartOver={startOver}
          />
        )}
      </div>

      {suggestions && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Suggested meals"
          className="fixed inset-0 z-30 flex items-center justify-center bg-black/50 px-5"
        >
          <div className="w-full max-w-md rounded-3xl bg-canvas p-5">
            <h2 className="text-center text-lg font-semibold">Pick this week&apos;s meals</h2>
            <p className="mb-3 text-center text-sm text-ink-muted">{suggestions.summary}</p>
            <SwipeDeck
              meals={suggestions.meals}
              onDone={finishSwiping}
              onOpen={setDetails}
              paused={Boolean(details)}
            />
          </div>
        </div>
      )}

      <MealDetails meal={details} onClose={() => setDetails(null)} />
      <Outlet />
    </Screen>
  )
}

/** Title and chips. Tapping them opens the recipe sheet (not in the landing-page demo). */
function MealSummary({ meal, onOpen }) {
  const body = (
    <>
      <h2 className="mt-1.5 text-lg font-semibold">{meal.title}</h2>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {meal.uses.map((u) => (
          <Chip key={u.label} variant={u.variant}>
            {u.label}
          </Chip>
        ))}
      </div>
    </>
  )
  if (!onOpen) return body
  return (
    <button
      type="button"
      aria-label={`Recipe for ${meal.title}`}
      className="block w-full text-left"
      onClick={() => onOpen(meal)}
    >
      {body}
      <span className="mt-2 block text-xs font-medium text-primary">
        Recipe and shopping list ›
      </span>
    </button>
  )
}

function subtitle(plan, status) {
  if (status === 'loading') return 'Planning your week…'
  if (!plan?.meals.length) return plan?.summary
  const n = plan.meals.length
  return `${n} meal${n === 1 ? '' : 's'} planned`
}

function Planning() {
  return (
    <div role="status" className="rounded-card bg-primary-soft p-4">
      <p className="font-semibold">Finding meals that use your soonest-expiring food…</p>
      <p className="mt-1.5 text-sm text-ink-muted">This can take up to half a minute.</p>
    </div>
  )
}

function PlanError({ onRetry }) {
  return (
    <div role="status" className="flex flex-col gap-3 rounded-card bg-urgent-bg p-4">
      <p className="font-semibold text-urgent-fg">Couldn&apos;t make a meal plan right now.</p>
      <p className="text-sm text-ink-muted">Check your connection, then try again in a minute.</p>
      <Button variant="secondary" onClick={onRetry}>
        Try again
      </Button>
    </div>
  )
}

function PlanBody({ plan, demo, onOpen, onRemove, onStartOver }) {
  if (!plan.meals.length) {
    return (
      <div className="flex flex-col gap-3 rounded-card border border-line bg-surface p-4">
        <p className="font-semibold">No meals picked yet.</p>
        <p className="text-sm text-ink-muted">
          {plan.summary || 'Get a fresh set of suggestions to choose from.'}
        </p>
        <Button onClick={onStartOver}>Get new suggestions</Button>
        <Button to="/app/pantry" variant="secondary">
          Go to pantry
        </Button>
      </div>
    )
  }

  const tripStarts = plan.meals.findIndex((meal) => meal.afterShopping)

  return (
    <>
      <ul aria-label="This week's meals" className="flex flex-col gap-3">
        {plan.meals.map((meal, i) => (
          <li key={meal.id} className="flex flex-col gap-3">
            {i === tripStarts && (
              <p className="text-xs font-semibold tracking-wide text-primary uppercase">
                Shopping day
                {plan.shoppingOn && ` · ${formatShortDate(plan.shoppingOn)}`}
              </p>
            )}
            <div className="rounded-card border border-line bg-surface p-4">
              <div className="flex items-center justify-between text-xs text-ink-muted">
                <span>
                  {meal.when}
                  {meal.afterShopping && <span className="text-primary"> · after shopping</span>}
                </span>
                {!demo && (
                  <button
                    type="button"
                    className="text-sm font-medium text-primary"
                    aria-label={`Remove ${meal.title}`}
                    onClick={() => onRemove(meal.id)}
                  >
                    Remove
                  </button>
                )}
              </div>
              <MealSummary meal={meal} onOpen={demo ? null : onOpen} />
            </div>
          </li>
        ))}
      </ul>
      {plan.moreDays > 0 && (
        <p className="mt-3 text-sm text-ink-muted">+ {plan.moreDays} more days</p>
      )}

      <GroceryList plan={plan} />

      <Button to="/app/meals/check-in" variant="secondary" className="mt-6">
        Log what you used
      </Button>
      {!demo && (
        <Button variant="secondary" className="mt-3" onClick={onStartOver}>
          Get new suggestions
        </Button>
      )}
    </>
  )
}

// Python's date.weekday() order, which the API uses: 0 is Monday.
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
// shoppingEveryWeeks options. 4 weeks stands in for "once a month".
const HOW_OFTEN = [
  [1, 'Every week'],
  [2, 'Every 2 weeks'],
  [3, 'Every 3 weeks'],
  [4, 'Every 4 weeks (monthly)'],
]

/** "Next trip: Wed, Nov 18" and why, from GET /me/shopping. */
function tripSummary(shopping) {
  if (!shopping) return 'Loading your shopping trip…'
  const { tripStatus, nextTrip, shoppingWeekday } = shopping
  if (tripStatus === 'overdue') {
    return `You were due to shop on ${WEEKDAYS[shoppingWeekday]}. Planning as if you'll go tomorrow.`
  }
  if (!nextTrip) return 'Pick the day you usually shop, or a date for your next trip.'
  const when = formatLongDate(nextTrip)
  if (tripStatus === 'override' && shoppingWeekday != null) {
    return `Next trip: ${when}, instead of your usual ${WEEKDAYS[shoppingWeekday]}.`
  }
  return `Next trip: ${when}.`
}

const selectClass = 'rounded-button border border-line bg-canvas px-2.5 py-1.5 text-sm'

function ShoppingTrip({ shopping, onChange, onShopped, saveFailed }) {
  const [today] = useState(() => isoDate(new Date()))
  const loading = shopping === null
  const overdue = shopping?.tripStatus === 'overdue'
  return (
    <section
      aria-label="Shopping trip"
      className="flex flex-col gap-3 rounded-card border border-line bg-surface p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <label htmlFor="shopping-weekday" className="text-sm font-semibold">
          I usually shop on
        </label>
        <select
          id="shopping-weekday"
          disabled={loading}
          value={shopping?.shoppingWeekday ?? ''}
          onChange={(e) =>
            onChange({ shoppingWeekday: e.target.value === '' ? null : Number(e.target.value) })
          }
          className={selectClass}
        >
          <option value="">No usual day</option>
          {WEEKDAYS.map((name, i) => (
            <option key={name} value={i}>
              {name}
            </option>
          ))}
        </select>
      </div>

      {shopping?.shoppingWeekday != null && (
        <div className="flex items-center justify-between gap-3">
          <label htmlFor="shopping-every" className="text-sm font-semibold">
            How often
          </label>
          <select
            id="shopping-every"
            value={shopping.shoppingEveryWeeks ?? 1}
            onChange={(e) => onChange({ shoppingEveryWeeks: Number(e.target.value) })}
            className={selectClass}
          >
            {HOW_OFTEN.map(([weeks, label]) => (
              <option key={weeks} value={weeks}>
                {label}
              </option>
            ))}
          </select>
        </div>
      )}

      <p role="status" className={`text-sm ${overdue ? 'font-medium text-soon-fg' : 'text-ink'}`}>
        {tripSummary(shopping)}
      </p>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <label htmlFor="shopping-on" className="text-xs text-ink-muted">
          Different date this time
        </label>
        <input
          id="shopping-on"
          type="date"
          min={today}
          disabled={loading}
          value={isoDate(shopping?.shoppingOn) ?? ''}
          onChange={(e) => {
            const [year, month, day] = e.target.value.split('-').map(Number)
            onChange({ shoppingOn: e.target.value ? new Date(year, month - 1, day) : null })
          }}
          className="rounded-button border border-line bg-canvas px-2.5 py-1.5 text-sm"
        />
        {shopping?.shoppingOn && (
          <button
            type="button"
            className="text-sm font-medium text-primary"
            onClick={() => onChange({ shoppingOn: null })}
          >
            {shopping.shoppingWeekday != null ? 'Use usual day' : 'Clear'}
          </button>
        )}
      </div>

      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-ink-muted">
          A receipt near your shopping day counts as the trip. Top-ups in between don&apos;t.
        </p>
        <button
          type="button"
          disabled={loading}
          onClick={onShopped}
          className="shrink-0 text-sm font-medium text-primary disabled:opacity-50"
        >
          I went shopping
        </button>
      </div>

      <label className="flex items-start gap-3">
        <input
          type="checkbox"
          role="switch"
          disabled={loading}
          checked={shopping?.planWithGroceries ?? true}
          onChange={(e) => onChange({ planWithGroceries: e.target.checked })}
          className="mt-0.5 size-5 shrink-0 accent-primary"
        />
        <span className="flex flex-col gap-0.5">
          <span className="text-sm font-medium">Plan meals with what I&apos;ll buy</span>
          <span className="text-xs text-ink-muted">
            {shopping?.planWithGroceries === false
              ? 'Every meal uses only what you have now. The grocery list is for later.'
              : 'Meals from shopping day on can use your grocery list. Before then, only what you have.'}
          </span>
        </span>
      </label>

      {saveFailed && (
        <p role="alert" className="text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}
    </section>
  )
}

function GroceryList({ plan }) {
  // Plans from an older API (or saved before the grocery list existed) only have `extras`.
  const groceries = plan.groceryList?.length
    ? plan.groceryList
    : (plan.extras ?? []).map((name) => ({ name, helpsUse: [] }))
  const trip = plan.shoppingOn ? formatLongDate(plan.shoppingOn) : 'your next trip'
  return (
    <section aria-label="Grocery list" className="mt-4 rounded-card bg-primary-soft p-4">
      <h2 className="text-[15px] font-semibold">Grocery list for {trip}</h2>
      {groceries.length === 0 ? (
        <p className="mt-2 text-sm">Nothing to buy. Every meal uses what you have.</p>
      ) : (
        <>
          <p className="mt-1 mb-3 text-xs text-ink-muted">
            Ranked by how soon the food it helps you use expires.
          </p>
          <ol className="flex flex-col gap-2.5">
            {groceries.map((grocery) => (
              <li key={grocery.name} className="flex flex-wrap items-center gap-1.5">
                <span className="font-semibold">{grocery.name}</span>
                {grocery.helpsUse.length > 0 && <span className="text-xs text-ink-muted">for</span>}
                {grocery.helpsUse.map((use) => (
                  <Chip key={use.label} variant={use.variant}>
                    {use.label}
                  </Chip>
                ))}
              </li>
            ))}
          </ol>
        </>
      )}
      <p className="mt-3 text-sm text-ink-muted">{plan.critic}</p>
    </section>
  )
}
