import { useEffect, useState } from 'react'
import { Outlet } from 'react-router'
import { api, AuthError, isoDate } from '../api/client'
import Button from '../components/Button'
import Chip from '../components/Chip'
import { PageHeader, Screen } from '../components/Screen'
import { mealPlan as demoPlan, shopping as demoShopping } from '../data/mock'
import { formatLongDate, formatShortDate } from '../lib/expiry'

// 06 Meal plan. Child route /meals/check-in renders the check-in sheet on top (07).
// `demo` keeps the mock plan and doesn't save anything, for the landing page's phone mockup.
export default function MealPlan({ demo = false }) {
  const [plan, setPlan] = useState(demo ? demoPlan : null)
  const [shopping, setShopping] = useState(demo ? demoShopping : null)
  const [planRequest, setPlanRequest] = useState(0)
  const [saveFailed, setSaveFailed] = useState(false)

  useEffect(() => {
    if (demo) return
    let current = true
    // Only a login error gets to the catches; the app is already on its way to the login screen.
    api
      .getShopping()
      .then((settings) => current && setShopping(settings))
      .catch(() => {})
    return () => {
      current = false
    }
  }, [demo])

  useEffect(() => {
    if (demo) return
    let current = true
    api
      .getPlan()
      .then((result) => current && setPlan(result))
      .catch(() => {})
    return () => {
      current = false
    }
  }, [demo, planRequest])

  // Shows the change at once, then saves it and replans. A failed save puts it back.
  async function updateShopping(changes, save) {
    const previous = shopping
    setShopping({ ...shopping, ...changes })
    setSaveFailed(false)
    if (demo) return
    try {
      setShopping(await save())
      setPlan(null)
      setPlanRequest((n) => n + 1)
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

  const tripStarts = plan?.meals.findIndex((meal) => meal.afterShopping) ?? -1

  return (
    <Screen withTabBar>
      <PageHeader title="This week" subtitle={plan ? plan.summary : 'Planning your week…'} />

      <ShoppingTrip
        shopping={shopping}
        onChange={changeShopping}
        onShopped={markShopped}
        saveFailed={saveFailed}
      />

      {plan === null ? (
        <p role="status" className="mt-4 text-sm text-ink-muted">
          Finding meals that use your soonest-expiring food first…
        </p>
      ) : (
        <>
          <ul className="mt-4 flex flex-col gap-3">
            {plan.meals.map((meal, i) => (
              <li key={meal.id} className="flex flex-col gap-3">
                {i === tripStarts && (
                  <p className="text-xs font-semibold tracking-wide text-primary uppercase">
                    Shopping day
                    {plan.shoppingOn && ` · ${formatShortDate(plan.shoppingOn)}`}
                  </p>
                )}
                <MealCard meal={meal} />
              </li>
            ))}
          </ul>
          {plan.moreDays > 0 && (
            <p className="mt-3 text-sm text-ink-muted">+ {plan.moreDays} more days</p>
          )}

          <GroceryList plan={plan} />
        </>
      )}

      <Button to="/app/meals/check-in" variant="secondary" className="mt-6">
        Log what you used
      </Button>

      <Outlet />
    </Screen>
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

function MealCard({ meal }) {
  return (
    <div className="rounded-card border border-line bg-surface p-4">
      <div className="flex items-center justify-between text-xs text-ink-muted">
        <span>
          {meal.when}
          {meal.afterShopping && <span className="text-primary"> · after shopping</span>}
        </span>
        <button type="button" className="text-sm font-medium text-primary">
          Swap
        </button>
      </div>
      <h2 className="mt-1.5 text-lg font-semibold">{meal.title}</h2>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {meal.uses.map((u) => (
          <Chip key={u.label} variant={u.variant}>
            {u.label}
          </Chip>
        ))}
      </div>
    </div>
  )
}

function GroceryList({ plan }) {
  const groceries = plan.groceryList ?? plan.extras.map((name) => ({ name, helpsUse: [] }))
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
