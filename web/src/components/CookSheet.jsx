import { useState } from 'react'
import { api, AuthError } from '../api/client'
import BottomSheet from './BottomSheet'
import Button from './Button'

/** "300 g", "250 ml", "2". */
function formatAmount(quantity, unit) {
  const value = Number.isInteger(quantity) ? quantity : Math.round(quantity * 10) / 10
  return unit === 'count' ? `${value}` : `${value} ${unit}`
}

/** What one pantry change says, and whether it's ticked to start with. */
function describe(change) {
  if (change.action === 'subtract') {
    const left = formatAmount(change.left, change.unit)
    return {
      text: `Take ${formatAmount(change.quantity, change.unit)} off (${left} left)`,
      ticked: true,
    }
  }
  if (change.action === 'use_up') return { text: 'Use it all up', ticked: true }
  return { text: 'Used it all up?', ticked: false }
}

/**
 * Finished cooking (step 8): asks first, as a double check, then shows what will come out of
 * the pantry (`POST /pantry/cook/preview`) with a tick for each, and saves only what stays ticked
 * (`POST /pantry/cook`). Amounts come from the recipe's measures (`meal.amounts`); where one
 * can't be worked out the user says whether the item is used up. Calls onCooked(meal) once the
 * pantry is updated.
 */
export default function CookSheet({ meal, onClose, onCooked }) {
  const [stage, setStage] = useState('ask') // ask | loading | review | saving
  const [changes, setChanges] = useState([])
  const [ticked, setTicked] = useState({})
  const [failed, setFailed] = useState(false)

  if (!meal) return null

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
      setTicked(Object.fromEntries(found.map((c) => [c.itemId, describe(c).ticked])))
      setStage('review')
    } catch (err) {
      if (err instanceof AuthError) return
      setFailed(true)
      setStage('ask')
    }
  }

  async function save() {
    setStage('saving')
    setFailed(false)
    const chosen = changes
      .filter((c) => ticked[c.itemId])
      .map((c) =>
        c.action === 'subtract'
          ? { itemId: c.itemId, quantity: c.quantity }
          : { itemId: c.itemId, usedUp: true },
      )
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
              <p className="mt-1 text-sm text-ink-muted">Untick anything you didn&apos;t use.</p>
              <ul aria-label="Pantry changes" className="mt-3 flex flex-col divide-y divide-line">
                {changes.map((change) => (
                  <li key={change.itemId}>
                    <label className="flex items-center gap-3 py-2.5">
                      <input
                        type="checkbox"
                        className="size-5 accent-primary"
                        checked={Boolean(ticked[change.itemId])}
                        onChange={(e) =>
                          setTicked({ ...ticked, [change.itemId]: e.target.checked })
                        }
                      />
                      <span className="flex min-w-0 flex-col">
                        <span className="text-[15px] font-medium">{change.itemName}</span>
                        <span className="text-sm text-ink-muted">{describe(change).text}</span>
                      </span>
                    </label>
                  </li>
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
