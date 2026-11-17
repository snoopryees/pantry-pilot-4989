import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { formatShortDate } from '../lib/expiry'
import { expiredItems, usePantry } from '../lib/usePantry'
import BottomSheet from './BottomSheet'

// "Later" hides the prompt until the app is opened again (a new tab or a relaunch).
const LATER_KEY = 'pp-expired-later'

function laterWasPicked() {
  try {
    return sessionStorage.getItem(LATER_KEY) === 'yes'
  } catch {
    return false
  }
}

/** The number on the installed app's icon, where the browser supports it. */
function showOnAppIcon(count) {
  try {
    const result = count > 0 ? navigator.setAppBadge?.(count) : navigator.clearAppBadge?.()
    result?.catch?.(() => {})
  } catch {
    // Not supported here. The prompt still shows when the app opens.
  }
}

function ExpiredRow({ item, onAnswered }) {
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  async function answer(outcome) {
    if (saving) return
    setSaving(true)
    setFailed(false)
    try {
      onAnswered(outcome, await api.logPantryItem(item.id, outcome))
    } catch {
      setFailed(true)
      setSaving(false)
    }
  }

  return (
    <li className="rounded-row border border-line bg-surface p-3.5">
      <p className="truncate text-[15px] font-semibold">{item.name}</p>
      <p className="text-[13px] text-ink-muted">Best before {formatShortDate(item.bestBefore)}</p>
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          disabled={saving}
          onClick={() => answer('tossed')}
          aria-label={`Throw away ${item.name}`}
          className="flex-1 rounded-button border border-line px-3 py-2.5 text-sm font-semibold transition-colors hover:bg-canvas disabled:opacity-50"
        >
          Throw it away
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => answer('still_good')}
          aria-label={`${item.name} is still good`}
          className="flex-1 rounded-button bg-primary px-3 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-primary-dark disabled:opacity-50"
        >
          It&apos;s still good
        </button>
      </div>
      {failed && (
        <p role="alert" className="mt-2 text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}
    </li>
  )
}

/**
 * Opens by itself when pantry items are past their best-before date and asks about each one:
 * throw it away (it leaves the pantry) or still good (its best-before moves to tomorrow, so it is
 * asked about again then). The count also shows on the installed app's icon.
 */
export default function ExpiredFoodPrompt() {
  const [pantry, setPantry] = usePantry()
  const [later, setLater] = useState(laterWasPicked)
  const expired = pantry ? expiredItems(pantry) : []

  useEffect(() => {
    if (pantry) showOnAppIcon(expired.length)
  }, [pantry, expired.length])

  function close() {
    try {
      sessionStorage.setItem(LATER_KEY, 'yes')
    } catch {
      // Private mode: it still closes for now.
    }
    setLater(true)
  }

  function answered(outcome, updated) {
    setPantry((current) =>
      outcome === 'tossed'
        ? current.filter((i) => i.id !== updated.id)
        : current.map((i) => (i.id === updated.id ? updated : i)),
    )
  }

  if (later || expired.length === 0) return null

  const count = expired.length
  return (
    <BottomSheet open onClose={close} labelledBy="expired-title">
      <p className="text-sm font-medium text-ink-muted">Pantry check</p>
      <h2 id="expired-title" className="mt-2 text-2xl font-bold">
        {count === 1 ? '1 item is' : `${count} items are`} past best-before
      </h2>
      <p className="mt-2 text-sm text-ink-muted">
        Best-before dates are guidance. Toss what&apos;s gone off. If something still looks and
        smells fine, we&apos;ll check on it again tomorrow.
      </p>
      <ul
        aria-label="Past best-before"
        className="mt-4 flex max-h-[50vh] flex-col gap-2 overflow-y-auto"
      >
        {expired.map((item) => (
          <ExpiredRow key={item.id} item={item} onAnswered={answered} />
        ))}
      </ul>
      <button
        type="button"
        onClick={close}
        className="mt-4 w-full py-2 text-sm font-semibold text-ink-muted"
      >
        Later
      </button>
    </BottomSheet>
  )
}
