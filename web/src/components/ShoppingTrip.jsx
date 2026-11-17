import { useEffect, useState } from 'react'
import { api, AuthError, isoDate } from '../api/client'
import { HOW_OFTEN, tripSummary, WEEKDAYS } from '../lib/shopping'

const selectClass = 'rounded-button border border-line bg-canvas px-2.5 py-1.5 text-sm'

// Basics meals may use without them being in the pantry. Keep in sync with Staple in
// api/app/models.py.
const STAPLES = [
  ['salt', 'Salt'],
  ['pepper', 'Pepper'],
  ['sugar', 'Sugar'],
  ['water', 'Water'],
]

/**
 * When the user shops (usual day, how often, a different date this time, "I went shopping") and
 * whether meals may use what they'll buy. Loads and saves /me/shopping itself. `onSaved` runs
 * after each successful save, because the meal plan depends on these.
 */
export default function ShoppingTrip({ onSaved }) {
  const [today] = useState(() => isoDate(new Date()))
  const [shopping, setShopping] = useState(null)
  const [saveFailed, setSaveFailed] = useState(false)

  useEffect(() => {
    let current = true
    // Only a login error gets to the catch; the app is already on its way to the login screen.
    api
      .getShopping()
      .then((settings) => current && setShopping(settings))
      .catch(() => {})
    return () => {
      current = false
    }
  }, [])

  // Shows the change at once, then saves it. A failed save puts it back.
  async function update(changes, save) {
    const previous = shopping
    setShopping({ ...shopping, ...changes })
    setSaveFailed(false)
    try {
      setShopping(await save())
      onSaved?.()
    } catch (err) {
      if (err instanceof AuthError) return
      setShopping(previous)
      setSaveFailed(true)
    }
  }

  const onChange = (changes) => update(changes, () => api.saveShopping({ ...shopping, ...changes }))
  const onShopped = () =>
    update({ shoppingOn: null, lastTrip: new Date(), outOfStaples: [] }, () => api.markShopped())
  const outOf = shopping?.outOfStaples ?? []
  const toggleStaple = (staple) =>
    onChange({
      outOfStaples: outOf.includes(staple)
        ? outOf.filter((s) => s !== staple)
        : STAPLES.map(([s]) => s).filter((s) => s === staple || outOf.includes(s)),
    })

  const loading = shopping === null
  const overdue = shopping?.tripStatus === 'overdue'
  return (
    <div className="flex flex-col gap-3 rounded-card border border-line bg-surface p-4">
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

      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-medium">Out of any basics?</legend>
        <p className="text-xs text-ink-muted">
          Meals count on salt, pepper, sugar and water. Tap any you&apos;ve run out of and it goes
          on your grocery list until you shop.
        </p>
        <div className="flex flex-wrap gap-2">
          {STAPLES.map(([staple, label]) => {
            const out = outOf.includes(staple)
            return (
              <button
                key={staple}
                type="button"
                disabled={loading}
                aria-pressed={out}
                onClick={() => toggleStaple(staple)}
                className={`rounded-full border px-3 py-1.5 text-sm disabled:opacity-50 ${
                  out
                    ? 'border-urgent-fg bg-urgent-bg font-medium text-urgent-fg'
                    : 'border-line bg-canvas text-ink'
                }`}
              >
                {out ? `Out of ${label.toLowerCase()}` : label}
              </button>
            )
          })}
        </div>
      </fieldset>

      {saveFailed && (
        <p role="alert" className="text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}
    </div>
  )
}
