import { useState } from 'react'
import { api, AuthError } from '../api/client'
import BottomSheet from './BottomSheet'
import Button from './Button'

/** "300 g", "250 ml", "2". */
function formatAmount(quantity, unit) {
  const value = Number.isInteger(quantity) ? quantity : Math.round(quantity * 10) / 10
  return unit === 'count' ? `${value}` : `${value} ${unit}`
}

const unitLabel = (unit) => (unit === 'count' ? '' : unit)

/**
 * How a row starts. A tracked item (its amount is known) gets an amount to take off: the
 * recipe's when it could be worked out, otherwise empty for the user to fill in. `all` means the
 * whole item is used. An untracked item can only be "used it all up", and starts unticked.
 */
function startingRow(change) {
  const tracked = change.itemQuantity != null
  if (change.action === 'subtract') {
    return { include: true, all: false, amount: String(change.quantity) }
  }
  if (change.action === 'use_up') return { include: true, all: true, amount: '' }
  return { include: false, all: !tracked, amount: '' }
}

/**
 * Finished cooking (step 8): asks first, as a double check, then shows what will come out of
 * the pantry (`POST /pantry/cook/preview`) and saves only the rows left ticked (`POST
 * /pantry/cook`). For an item whose amount is tracked, the row takes an amount off: the recipe's
 * (from `meal.amounts`) when it could be worked out, or one the user types, with a "Used it all
 * up" button for when the whole thing went in. Calls onCooked(meal) once the pantry is updated.
 */
export default function CookSheet({ meal, onClose, onCooked }) {
  const [stage, setStage] = useState('ask') // ask | loading | review | saving
  const [changes, setChanges] = useState([])
  const [rows, setRows] = useState({})
  const [failed, setFailed] = useState(false)

  if (!meal) return null

  const setRow = (id, update) => setRows({ ...rows, [id]: { ...rows[id], ...update } })

  async function review() {
    setStage('loading')
    setFailed(false)
    const amounts = new Map((meal.amounts ?? []).map((a) => [a.name.toLowerCase(), a]))
    const ingredients = (meal.ingredients ?? []).map((name) => {
      const amount = amounts.get(name.toLowerCase())
      return { name, quantity: amount?.quantity ?? null, unit: amount?.unit ?? null }
    })
    try {
      const found = await api.cookPreview(ingredients)
      setChanges(found)
      setRows(Object.fromEntries(found.map((c) => [c.itemId, startingRow(c)])))
      setStage('review')
    } catch (err) {
      if (err instanceof AuthError) return
      setFailed(true)
      setStage('ask')
    }
  }

  /** What one row asks the API to do, or null to leave the item alone. */
  function changeFor(change) {
    const row = rows[change.itemId]
    if (!row?.include) return null
    const tracked = change.itemQuantity != null
    const amount = Number(row.amount)
    if (!tracked || row.all || amount >= change.itemQuantity) {
      return { itemId: change.itemId, usedUp: true }
    }
    return amount > 0 ? { itemId: change.itemId, quantity: amount } : null
  }

  async function save() {
    setStage('saving')
    setFailed(false)
    const chosen = changes.map(changeFor).filter(Boolean)
    try {
      if (chosen.length) await api.cook(chosen)
      onCooked(meal)
    } catch (err) {
      if (err instanceof AuthError) return
      setFailed(true)
      setStage('review')
    }
  }

  return (
    <BottomSheet open onClose={onClose} labelledBy="cook-title">
      {stage === 'ask' || stage === 'loading' ? (
        <>
          <h2 id="cook-title" className="text-lg font-semibold">
            Did you finish cooking {meal.title}?
          </h2>
          <p className="mt-1 text-sm text-ink-muted">
            If you did, we&apos;ll take what it used out of your pantry. You can check it first.
          </p>
          {failed && (
            <p role="alert" className="mt-3 text-sm text-urgent-fg">
              Couldn&apos;t reach your pantry. Try again.
            </p>
          )}
          <div className="mt-5 flex flex-col gap-2">
            <Button onClick={review} disabled={stage === 'loading'}>
              {stage === 'loading' ? 'Checking your pantry…' : 'Yes, I cooked it'}
            </Button>
            <Button variant="secondary" onClick={onClose}>
              Not yet
            </Button>
          </div>
        </>
      ) : (
        <>
          <h2 id="cook-title" className="text-lg font-semibold">
            Update your pantry
          </h2>
          {changes.length === 0 ? (
            <p className="mt-1 text-sm text-ink-muted">
              Nothing to take out: this meal didn&apos;t use anything from your pantry.
            </p>
          ) : (
            <>
              <p className="mt-1 text-sm text-ink-muted">
                Check how much you used. Untick anything you didn&apos;t use.
              </p>
              <ul
                aria-label="Pantry changes"
                className="mt-3 flex max-h-[55dvh] flex-col divide-y divide-line overflow-y-auto"
              >
                {changes.map((change) => (
                  <CookRow
                    key={change.itemId}
                    change={change}
                    row={rows[change.itemId] ?? startingRow(change)}
                    onChange={(update) => setRow(change.itemId, update)}
                  />
                ))}
              </ul>
            </>
          )}
          {failed && (
            <p role="alert" className="mt-3 text-sm text-urgent-fg">
              Couldn&apos;t update your pantry. Try again.
            </p>
          )}
          <div className="mt-5 flex flex-col gap-2">
            <Button onClick={save} disabled={stage === 'saving'}>
              {stage === 'saving' ? 'Updating…' : 'Update pantry'}
            </Button>
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </>
      )}
    </BottomSheet>
  )
}

/** One pantry item: a tick, then how much of it was used. */
function CookRow({ change, row, onChange }) {
  const tracked = change.itemQuantity != null
  const amount = Number(row.amount)
  const left = tracked && amount > 0 ? Math.max(change.itemQuantity - amount, 0) : null

  return (
    <li className="flex items-start gap-3 py-3">
      <input
        type="checkbox"
        aria-label={`Update ${change.itemName}`}
        className="mt-1 size-5 shrink-0 accent-primary"
        checked={row.include}
        onChange={(e) => onChange({ include: e.target.checked })}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="text-[15px] font-medium">{change.itemName}</span>
        {!tracked ? (
          <span className="text-sm text-ink-muted">
            {row.include ? 'Used it all up' : 'Used it all up?'}
          </span>
        ) : row.all ? (
          <span className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-ink-muted">
              Use all {formatAmount(change.itemQuantity, change.itemUnit)}
            </span>
            <button
              type="button"
              className="font-medium text-primary"
              onClick={() => onChange({ all: false })}
            >
              Just some
            </button>
          </span>
        ) : (
          <span className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex items-center gap-1.5 text-ink-muted">
              Take off
              <input
                type="number"
                inputMode="decimal"
                min="0"
                aria-label={`How much ${change.itemName} you used`}
                className="w-20 rounded-lg border border-line bg-surface px-2 py-1 text-ink"
                value={row.amount}
                placeholder="0"
                onChange={(e) =>
                  onChange({ amount: e.target.value, include: Number(e.target.value) > 0 })
                }
              />
              {unitLabel(change.itemUnit)}
            </label>
            {left != null && (
              <span className="text-ink-muted">({formatAmount(left, change.itemUnit)} left)</span>
            )}
            <button
              type="button"
              className="font-medium text-primary"
              onClick={() => onChange({ all: true, include: true })}
            >
              Used it all up
            </button>
          </span>
        )}
      </div>
    </li>
  )
}
