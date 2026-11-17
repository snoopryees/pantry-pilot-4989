import { useState } from 'react'
import { api, AuthError, isoDate } from '../api/client'
import { formatAmount, stepFor, UNITS } from '../lib/amount'
import BottomSheet from './BottomSheet'
import Button from './Button'

const fieldClass =
  'rounded-button border border-line bg-canvas px-3 py-2 text-base text-ink focus:border-primary focus:outline-none'

/**
 * Edit one pantry item: its best-before date and how much is left. The amount is in grams, mL or
 * a count, with quick Use / Add buttons (use 100 g of rice, add 2 apples). Saving with nothing
 * left takes it out of the pantry as used. `onSaved` gets the updated item, `onRemoved` its id.
 */
export default function EditItemSheet({ item, onClose, onSaved, onRemoved }) {
  const [bestBefore, setBestBefore] = useState(() => isoDate(item.bestBefore) ?? '')
  const [unit, setUnit] = useState(item.unit ?? '')
  const [quantity, setQuantity] = useState(item.quantity == null ? '' : String(item.quantity))
  const [step, setStep] = useState(() => String(stepFor(item.unit)))
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  const tracked = unit !== ''
  const amount = Number(quantity)
  const amountValid = !tracked || (quantity !== '' && Number.isFinite(amount) && amount >= 0)
  const usedUp = tracked && amountValid && amount === 0
  const change = Number(step)
  const canChange = tracked && amountValid && Number.isFinite(change) && change > 0

  function pickUnit(next) {
    setUnit(next)
    setStep(String(stepFor(next)))
    if (next === '') setQuantity('')
  }

  // Quick Use / Add: never below zero, rounded so 0.1 + 0.2 doesn't show 0.30000000000000004.
  function adjust(sign) {
    const next = Math.max(0, Math.round((amount + sign * change) * 100) / 100)
    setQuantity(String(next))
  }

  async function save() {
    setSaving(true)
    setFailed(false)
    try {
      if (usedUp) {
        await api.logPantryItem(item.id, 'used')
        onRemoved(item.id)
      } else {
        const updated = await api.updatePantryItem(item.id, {
          bestBefore: bestBefore || null,
          quantity: tracked ? amount : null,
          unit: tracked ? unit : null,
        })
        onSaved(updated)
      }
    } catch (err) {
      setSaving(false)
      if (!(err instanceof AuthError)) setFailed(true)
    }
  }

  return (
    <BottomSheet open onClose={onClose} labelledBy="edit-item-title">
      <p className="text-sm font-medium text-ink-muted">Edit food</p>
      <h2 id="edit-item-title" className="mt-1 text-2xl font-bold">
        {item.name}
      </h2>

      <div className="mt-4 flex flex-col gap-1.5">
        <label htmlFor="edit-best-before" className="text-sm font-semibold">
          Best before
        </label>
        <div className="flex items-center gap-3">
          <input
            id="edit-best-before"
            type="date"
            value={bestBefore}
            onChange={(e) => setBestBefore(e.target.value)}
            className={fieldClass}
          />
          {bestBefore && (
            <button
              type="button"
              className="text-sm font-medium text-primary"
              onClick={() => setBestBefore('')}
            >
              No date
            </button>
          )}
        </div>
      </div>

      <div className="mt-4 flex flex-col gap-1.5">
        <label htmlFor="edit-unit" className="text-sm font-semibold">
          How much is left
        </label>
        <div className="flex gap-2">
          {tracked && (
            <input
              id="edit-quantity"
              aria-label="Amount left"
              type="number"
              inputMode="decimal"
              min="0"
              step="any"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className={`${fieldClass} w-28 min-w-0`}
            />
          )}
          <select
            id="edit-unit"
            value={unit}
            onChange={(e) => pickUnit(e.target.value)}
            className={`${fieldClass} min-w-0 flex-1`}
          >
            <option value="">Not tracked</option>
            {UNITS.map((u) => (
              <option key={u.value} value={u.value}>
                {u.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {tracked && (
        <div className="mt-3 flex items-center gap-2">
          <Button
            variant="secondary"
            className="w-auto! flex-1 px-3!"
            disabled={!canChange || amount === 0}
            onClick={() => adjust(-1)}
          >
            Use
          </Button>
          <input
            aria-label="Change by"
            type="number"
            inputMode="decimal"
            min="0"
            step="any"
            value={step}
            onChange={(e) => setStep(e.target.value)}
            className={`${fieldClass} w-24 min-w-0 text-center`}
          />
          <span className="text-sm text-ink-muted">
            {unit === 'count' ? '' : unit === 'ml' ? 'mL' : unit}
          </span>
          <Button
            variant="secondary"
            className="w-auto! flex-1 px-3!"
            disabled={!canChange}
            onClick={() => adjust(1)}
          >
            Add
          </Button>
        </div>
      )}

      <p role="status" className="mt-3 min-h-5 text-sm text-ink-muted">
        {usedUp
          ? 'None left. Saving takes it out of your pantry as used.'
          : tracked && amountValid
            ? `${formatAmount(amount, unit)} left after saving.`
            : !amountValid
              ? 'Enter how much is left.'
              : ''}
      </p>

      {failed && (
        <p role="alert" className="mt-1 text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}

      <div className="mt-4 flex flex-col gap-3">
        <Button disabled={saving || !amountValid} onClick={save}>
          {usedUp ? 'Save and remove' : 'Save'}
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </BottomSheet>
  )
}
