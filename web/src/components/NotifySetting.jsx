import { useEffect, useState } from 'react'
import { AuthError } from '../api/client'
import { disablePush, enablePush, pushStatus } from '../lib/push'

const NOTES = {
  install:
    'On iPhone and iPad, add Pantry Pilot to your Home Screen first (Share, then Add to Home Screen), then turn this on in the installed app.',
  unsupported: "This browser can't show notifications from Pantry Pilot.",
  dev: 'Notifications need the built app: the dev server has no service worker. In web/, run npm run build, then npm run preview.',
  denied:
    'Notifications are blocked for Pantry Pilot. Allow them in your browser or phone settings, then come back here.',
  failed: "That didn't work. Check your connection and try again.",
}

/** "Notify me": a daily notification when food passes its best-before date, even when the app is
 * closed. The permission question has to come from a tap, so it's only asked from the switch. */
export default function NotifySetting() {
  const [status, setStatus] = useState(null) // pushStatus() values, or 'failed'
  const [busy, setBusy] = useState(false)
  const [reason, setReason] = useState('')

  useEffect(() => {
    let active = true
    pushStatus()
      .then((value) => active && setStatus(value))
      .catch(() => active && setStatus('unsupported'))
    return () => {
      active = false
    }
  }, [])

  const on = status === 'on'
  const canToggle = status === 'on' || status === 'off' || status === 'failed'

  async function toggle() {
    setBusy(true)
    setReason('')
    try {
      setStatus(await (on ? disablePush() : enablePush()))
    } catch (err) {
      console.error('[push]', err)
      setReason(err.message)
      setStatus(err instanceof AuthError ? 'off' : 'failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rounded-row border border-line bg-surface p-3.5">
      <div className="flex items-center gap-3">
        <div className="flex-1">
          <p id="notify-label" className="text-[15px] font-semibold">
            Notify me
          </p>
          <p className="text-[13px] text-ink-muted">
            Once a day, when food passes its best-before date, so you can toss it or keep
            what&apos;s still good.
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-labelledby="notify-label"
          disabled={!canToggle || busy}
          onClick={toggle}
          className={`relative h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
            on ? 'bg-primary' : 'bg-line'
          }`}
        >
          <span
            aria-hidden="true"
            className={`absolute top-0.5 left-0.5 size-6 rounded-full bg-surface shadow transition-transform ${
              on ? 'translate-x-5' : ''
            }`}
          />
        </button>
      </div>
      {NOTES[status] && (
        <p role={status === 'failed' ? 'alert' : 'note'} className="mt-2 text-xs text-ink-muted">
          {NOTES[status]}
          {status === 'failed' && reason && <span className="block">{reason}</span>}
        </p>
      )}
    </div>
  )
}
