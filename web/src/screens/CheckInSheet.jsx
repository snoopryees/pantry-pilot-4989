import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import BottomSheet from '../components/BottomSheet'
import Button from '../components/Button'
import { byBestBefore, daysLeft, usePantry } from '../lib/usePantry'

function dateDetail(days) {
  if (days == null) return "It doesn't have a best-before date yet."
  if (days < 0) return "It's past its best-before date."
  if (days === 0) return 'It reaches its best-before date today.'
  if (days === 1) return 'It reaches its best-before date tomorrow.'
  return `It reaches its best-before date in ${days} days.`
}

// 07 Check-in. Asks about the item closest to its best-before date.
export default function CheckInSheet() {
  const navigate = useNavigate()
  const [pantry, setPantry] = usePantry()
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  const close = () => navigate('/app/meals')

  const item = pantry ? [...pantry].sort(byBestBefore)[0] : undefined
  const shortName = item?.name.split(',')[0].toLowerCase()

  async function answer(outcome) {
    if (saving) return
    setSaving(true)
    setFailed(false)
    try {
      const updated = await api.logPantryItem(item.id, outcome)
      // "Used" and "tossed" take it out of the pantry; keep the shared copy in step.
      setPantry((current) =>
        outcome === 'kept'
          ? current.map((i) => (i.id === updated.id ? updated : i))
          : current.filter((i) => i.id !== item.id),
      )
      close()
    } catch {
      setFailed(true)
      setSaving(false)
    }
  }

  if (!item) {
    return (
      <BottomSheet open onClose={close} labelledBy="checkin-title">
        <h2 id="checkin-title" className="text-2xl font-bold">
          {pantry ? 'Nothing to check in' : 'Checking your pantry…'}
        </h2>
        <div className="mt-4">
          <Button onClick={close}>Close</Button>
        </div>
      </BottomSheet>
    )
  }

  return (
    <BottomSheet open onClose={close} labelledBy="checkin-title">
      <p className="text-sm font-medium text-ink-muted">Quick check-in</p>
      <h2 id="checkin-title" className="mt-2 text-2xl font-bold">
        Did you finish the {shortName}?
      </h2>
      <p className="mt-2 text-sm text-ink-muted">
        {dateDetail(daysLeft(item))} Your answer keeps the pantry accurate.
      </p>
      <div className="mt-4 flex flex-col gap-3">
        <Button onClick={() => answer('used')}>Yes, used it</Button>
        <Button variant="secondary" onClick={() => answer('tossed')}>
          Tossed it
        </Button>
        <Button variant="secondary" onClick={() => answer('kept')}>
          Still have some
        </Button>
      </div>
      {failed && (
        <p role="alert" className="mt-3 text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}
      <p className="mt-4 text-xs text-ink-muted">
        Tossed items teach PantryPilot to shorten estimates for your home.
      </p>
    </BottomSheet>
  )
}
