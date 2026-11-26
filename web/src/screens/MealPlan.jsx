import { useCallback, useEffect, useState } from 'react'
import { Link, Outlet } from 'react-router'
import { api } from '../api/client'
import Button from '../components/Button'
import Chip from '../components/Chip'
import CookSheet from '../components/CookSheet'
import MealDetails from '../components/MealDetails'
import MealPhoto from '../components/MealPhoto'
import MealSource from '../components/MealSource'
import { PageHeader, Screen } from '../components/Screen'
import SwipeDeck from '../components/SwipeDeck'
import { mealPlan as demoPlan, shopping as demoShopping } from '../data/mock'
import { useAuth } from '../lib/authContext'
import { formatLongDate, formatShortDate } from '../lib/expiry'
import { groceryGroups } from '../lib/groceryGroups'
import { clearPantryCache } from '../lib/usePantry'
import {
  clearPlan,
  clearSuggestions,
  keepAccepted,
  loadPlan,
  loadSuggestions,
  savePlan,
  saveSuggestions,
} from '../lib/mealPlanStore'
import { tripSummary } from '../lib/shopping'

// 06 Meal plan. Child route /meals/check-in renders the check-in sheet on top (07).
//
// Flow: no saved plan → ask the API (the AI planner) → swipe through the suggestions → the
// accepted ones become this week's plan, saved in this browser until "Get new suggestions".
// A saved plan rolls forward each day (past meals drop off); the deck's suggestions are kept
// for the day too, so leaving the tab mid-swipe doesn't ask the AI again.
// The shopping trip is set on the Profile tab, which forgets the plan when it changes, so the
// next visit here asks for new suggestions.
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
  const [busy, setBusy] = useState(false) // the error was the planner's LLM (503), not the network
  const [details, setDetails] = useState(null) // the meal whose recipe sheet is open
  const [cooking, setCooking] = useState(null) // the meal in the finished-cooking check
  const [shopping, setShopping] = useState(demo ? demoShopping : null)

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
      .catch((err) => {
        if (!active) return
        setBusy(err?.status === 503)
        setStatus('error')
      })
    return () => {
      active = false
    }
  }, [demo, userKey, showResult])

  async function suggest() {
    setStatus('loading')
    try {
      showResult(await api.getPlan())
    } catch (err) {
      setBusy(err?.status === 503)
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

  // Finished cooking: the pantry was updated, so the meal leaves the plan (like Remove, which
  // also drops groceries only it needed), and the cached pantry is forgotten so Home and Pantry
  // show what's left.
  function cooked(meal) {
    remove(meal.id)
    clearPantryCache()
    setCooking(null)
    setDetails(null)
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

  return (
    <Screen withTabBar>
      <PageHeader title="This week" subtitle={subtitle(plan, status)} />

      <TripLine shopping={shopping} demo={demo} />

      <div className="mt-4">
        {status === 'loading' && <Planning />}
        {status === 'error' && <PlanError busy={busy} onRetry={suggest} />}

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

      <MealDetails
        meal={details}
        onClose={() => setDetails(null)}
        // Only a meal in the plan can be cooked, not a suggestion still in the deck.
        onCook={
          !demo && !suggestions && plan?.meals.some((m) => m.id === details?.id) ? setCooking : null
        }
      />
      {/* key: a fresh sheet for each meal, so one meal's pantry list (or a stuck "Updating…")
          never carries over to the next and takes the same food out twice. */}
      <CookSheet
        key={cooking?.id}
        meal={cooking}
        onClose={() => setCooking(null)}
        onCooked={cooked}
      />
      <Outlet />
    </Screen>
  )
}

/** Title and chips. Tapping them opens the recipe sheet (not in the landing-page demo). */
function MealSummary({ meal, onOpen }) {
  const body = (
    <>
      <MealPhoto src={meal.image} className="mt-2 h-36 w-full rounded-xl" logoWidth={64} />
      <MealSource meal={meal} className="mt-2.5" />
      <h3 className="mt-1 text-lg font-semibold">{meal.title}</h3>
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

/**
 * The meals split into days, in order: [{ key, heading, meals }]. `day` is days from today (the
 * saved plan is rolled forward, so it stays right). Plans saved before `day` existed fall back to
 * the day part of `when` ("Thu · Dinner").
 */
function groupByDay(meals, today = new Date()) {
  const groups = []
  for (const meal of meals) {
    const key = meal.day ?? meal.when?.split(' · ')[0] ?? ''
    let group = groups.find((g) => g.key === key)
    if (!group) {
      group = { key, heading: dayHeading(key, today), meals: [] }
      groups.push(group)
    }
    group.meals.push(meal)
  }
  return groups
}

function dayHeading(day, today) {
  if (typeof day !== 'number') return day === 'Tonight' ? 'Today' : day
  if (day === 0) return 'Today'
  if (day === 1) return 'Tomorrow'
  const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() + day)
  return date.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' })
}

/** "Dinner", from the meal slot, or the end of `when` for plans saved before slots existed. */
function slotName(meal) {
  const slot = meal.meal ?? meal.when?.split(' · ')[1] ?? ''
  return slot.charAt(0).toUpperCase() + slot.slice(1)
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
      <p className="mt-1.5 text-sm text-ink-muted">This can take up to a minute.</p>
    </div>
  )
}

/** `busy`: the API answered but its LLM couldn't be reached (503). Otherwise the request itself
 * failed (no connection, or the API was restarting), which a retry usually fixes at once. */
function PlanError({ busy, onRetry }) {
  return (
    <div role="status" className="flex flex-col gap-3 rounded-card bg-urgent-bg p-4">
      <p className="font-semibold text-urgent-fg">Couldn&apos;t make a meal plan right now.</p>
      <p className="text-sm text-ink-muted">
        {busy
          ? 'The meal planner is busy. Try again in a minute.'
          : "Couldn't reach Pantry Pilot. Check your connection, then try again."}
      </p>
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

  const days = groupByDay(plan.meals)
  const tripStarts = days.findIndex((group) => group.meals.some((meal) => meal.afterShopping))

  return (
    <>
      <ul aria-label="This week's meals" className="flex flex-col gap-5">
        {days.map((group, i) => (
          <li key={group.key} className="flex flex-col gap-2.5">
            {i === tripStarts && (
              <p className="text-xs font-semibold tracking-wide text-primary uppercase">
                Shopping day
                {plan.shoppingOn && ` · ${formatShortDate(plan.shoppingOn)}`}
              </p>
            )}
            <h2 className="text-[15px] font-semibold">
              {group.heading}
              {group.meals.some((meal) => meal.afterShopping) && (
                <span className="text-xs font-normal text-primary"> · after shopping</span>
              )}
            </h2>
            <ul aria-label={`${group.heading}'s meals`} className="flex flex-col gap-3">
              {group.meals.map((meal) => (
                <li key={meal.id} className="rounded-card border border-line bg-surface p-4">
                  <div className="flex items-center justify-between text-xs text-ink-muted">
                    <span>{slotName(meal)}</span>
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
                </li>
              ))}
            </ul>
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

/** When the next trip is, with a link to change it on the Profile tab. */
function TripLine({ shopping, demo }) {
  const overdue = shopping?.tripStatus === 'overdue'
  return (
    <section
      aria-label="Shopping trip"
      className="flex items-center justify-between gap-3 rounded-card border border-line bg-surface px-4 py-3"
    >
      <p role="status" className={`text-sm ${overdue ? 'font-medium text-soon-fg' : 'text-ink'}`}>
        {tripSummary(shopping)}
      </p>
      {!demo && (
        <Link
          to="/app/profile"
          className="shrink-0 text-sm font-medium text-primary"
          aria-label="Change shopping trip"
        >
          Change
        </Link>
      )}
    </section>
  )
}

/**
 * The grocery list for the next trip, by meal (soonest first): each meal, then what it still
 * needs. Something two meals need is listed once, under the first, saying which other meals it's
 * for (see lib/groceryGroups.js). Groceries no meal names come last.
 */
function GroceryList({ plan }) {
  const { groups, other } = groceryGroups(plan)
  const trip = plan.shoppingOn ? formatLongDate(plan.shoppingOn) : 'your next trip'
  const empty = groups.length === 0 && other.length === 0
  return (
    <section aria-label="Grocery list" className="mt-4 rounded-card bg-primary-soft p-4">
      <h2 className="text-[15px] font-semibold">Grocery list for {trip}</h2>
      {empty ? (
        <p className="mt-2 text-sm">Nothing to buy. Every meal uses what you have.</p>
      ) : (
        <>
          <p className="mt-1 mb-3 text-xs text-ink-muted">
            By meal, soonest first. Something two meals need is listed once.
          </p>
          <div className="flex flex-col gap-4">
            {groups.map(({ meal, items, shared }) => (
              <div key={meal.id}>
                <h3 className="text-sm font-semibold">
                  {meal.title} <span className="font-normal text-ink-muted">· {meal.when}</span>
                </h3>
                {items.length > 0 && (
                  <ul
                    aria-label={`Groceries for ${meal.title}`}
                    className="mt-1.5 flex flex-col gap-1.5"
                  >
                    {items.map((item) => (
                      <li key={item.name} className="flex flex-wrap items-center gap-1.5 pl-3">
                        <span>{item.name}</span>
                        {item.beforeTrip && <Chip variant="soon">Buy before the trip</Chip>}
                        {item.alsoFor.length > 0 && (
                          <span className="text-xs text-ink-muted">
                            also for {item.alsoFor.map((m) => m.title).join(', ')}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {shared.length > 0 && (
                  <p className="mt-1 pl-3 text-xs text-ink-muted">
                    {items.length > 0 ? 'Also uses' : 'Uses'} {shared.join(', ')}, listed above
                  </p>
                )}
              </div>
            ))}
            {other.length > 0 && (
              <div>
                {groups.length > 0 && <h3 className="text-sm font-semibold">Other groceries</h3>}
                <ul aria-label="Other groceries" className="mt-1.5 flex flex-col gap-2.5">
                  {other.map((grocery) => (
                    <li key={grocery.name} className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold">{grocery.name}</span>
                      {grocery.beforeTrip && <Chip variant="soon">Buy before the trip</Chip>}
                      {grocery.helpsUse.length > 0 && (
                        <span className="text-xs text-ink-muted">for</span>
                      )}
                      {grocery.helpsUse.map((use) => (
                        <Chip key={use.label} variant={use.variant}>
                          {use.label}
                        </Chip>
                      ))}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </>
      )}
      <p className="mt-3 text-sm text-ink-muted">{plan.critic}</p>
    </section>
  )
}
