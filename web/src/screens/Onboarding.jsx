import { useState } from 'react'
import { useNavigate } from 'react-router'
import { AuthError, api } from '../api/client'
import { LockupCompact } from '../components/Brand'
import Button from '../components/Button'
import PreferenceFields from '../components/PreferenceFields'
import { Screen } from '../components/Screen'
import { ALLERGY_NOTE, EMPTY_PREFERENCES, SECTIONS } from '../data/preferences'

// First sign-in: allergies → diet → cuisines, one step at a time. "Skip for now" saves whatever
// has been picked so far (often nothing) and the user can change it later in Food preferences.
export default function Onboarding() {
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const [preferences, setPreferences] = useState(EMPTY_PREFERENCES)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const section = SECTIONS[step]
  const last = step === SECTIONS.length - 1

  async function save() {
    setSaving(true)
    setError('')
    try {
      await api.savePreferences(preferences)
      navigate('/app', { replace: true })
    } catch (err) {
      setSaving(false)
      // A login error is already sending them to the login screen.
      if (!(err instanceof AuthError)) {
        setError("That didn't save. Check your connection and try again.")
      }
    }
  }

  return (
    <Screen>
      <header className="mt-8 mb-6 flex flex-col items-start gap-3">
        <LockupCompact size={28} />
        <p className="text-[13px] font-medium text-ink-muted">
          Step {step + 1} of {SECTIONS.length}
        </p>
        <div aria-hidden="true" className="flex w-full gap-1.5">
          {SECTIONS.map((s, i) => (
            <span
              key={s.key}
              className={`h-1 flex-1 rounded-full ${i <= step ? 'bg-primary' : 'bg-line'}`}
            />
          ))}
        </div>
        <h1 className="text-[26px] leading-tight font-bold">{section.title}</h1>
        <p className="text-sm text-ink-muted">{section.hint}</p>
      </header>

      <PreferenceFields section={section} value={preferences} onChange={setPreferences} />
      {section.key === 'allergies' && <p className="mt-4 text-xs text-ink-muted">{ALLERGY_NOTE}</p>}

      {error && (
        <p role="alert" className="mt-4 text-sm text-urgent-fg">
          {error}
        </p>
      )}

      <div className="mt-auto flex flex-col gap-3 pt-8">
        <Button disabled={saving} onClick={last ? save : () => setStep(step + 1)}>
          {last ? 'Save' : 'Next'}
        </Button>
        {step > 0 && (
          <Button variant="secondary" disabled={saving} onClick={() => setStep(step - 1)}>
            Back
          </Button>
        )}
        <button
          type="button"
          disabled={saving}
          onClick={save}
          className="self-center py-2 text-sm font-medium text-primary disabled:opacity-50"
        >
          Skip for now
        </button>
      </div>
    </Screen>
  )
}
