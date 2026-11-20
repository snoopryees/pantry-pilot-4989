import { useEffect, useState } from 'react'
import { api } from '../api/client'

const plural = (n, one, many) => (n === 1 ? one : many)

/**
 * "Help train the detector": whether checked haul photos from Add loose items go into the grocery
 * detector's training set. On until turned off. Also deletes the photos already shared, which
 * asks once more first because it can't be undone.
 */
export default function TrainingSetting() {
  const [settings, setSettings] = useState(null) // { share, photoCount }
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    let active = true
    api
      .getTrainingSettings()
      .then((value) => active && setSettings(value))
      .catch(() => active && setProblem("Couldn't load this setting."))
    return () => {
      active = false
    }
  }, [])

  async function run(change) {
    setBusy(true)
    setProblem('')
    try {
      setSettings(await change())
    } catch {
      setProblem("That didn't work. Check your connection and try again.")
    } finally {
      setBusy(false)
      setConfirming(false)
    }
  }

  const on = settings?.share ?? false
  const count = settings?.photoCount ?? 0

  return (
    <div className="rounded-row border border-line bg-surface p-3.5">
      <div className="flex items-center gap-3">
        <div className="flex-1">
          <p id="training-label" className="text-[15px] font-semibold">
            Help train the detector
          </p>
          <p className="text-[13px] text-ink-muted">
            When you add loose items, share the photo and your fixes to its boxes so the grocery
            detector gets better.
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-labelledby="training-label"
          disabled={!settings || busy}
          onClick={() => run(() => api.saveTrainingSettings(!on))}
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

      {count > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted">
          <span>
            You&apos;ve shared {count} {plural(count, 'photo', 'photos')}.
          </span>
          {confirming ? (
            <span className="flex flex-wrap gap-x-3 gap-y-1">
              <button
                type="button"
                disabled={busy}
                className="font-semibold text-urgent-fg"
                onClick={() => run(() => api.deleteTrainingPhotos())}
              >
                Delete {plural(count, 'it', 'all')} for good
              </button>
              <button type="button" className="font-semibold" onClick={() => setConfirming(false)}>
                Keep
              </button>
              <span className="basis-full">
                Photos already copied to the team&apos;s training set stay there until the team
                removes them.
              </span>
            </span>
          ) : (
            <button
              type="button"
              className="font-semibold text-urgent-fg"
              onClick={() => setConfirming(true)}
            >
              Delete my shared photos
            </button>
          )}
        </div>
      )}

      {problem && (
        <p role="alert" className="mt-2 text-xs text-urgent-fg">
          {problem}
        </p>
      )}
    </div>
  )
}
