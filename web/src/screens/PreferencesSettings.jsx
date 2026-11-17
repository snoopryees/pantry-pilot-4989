import { useEffect, useState } from 'react'
import { AuthError, api } from '../api/client'
import Button from '../components/Button'
import NotifySetting from '../components/NotifySetting'
import PreferenceFields from '../components/PreferenceFields'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { ALLERGY_NOTE, EMPTY_PREFERENCES, SECTIONS } from '../data/preferences'

// Edit the answers from the first-sign-in prompt, and turn on notifications. Linked from Home.
export default function PreferencesSettings() {
  const [preferences, setPreferences] = useState(null)
  const [status, setStatus] = useState('idle') // idle | saving | saved | failed

  useEffect(() => {
    let active = true
    api
      .getMe()
      .then((me) => active && setPreferences({ ...EMPTY_PREFERENCES, ...me.preferences }))
      // Only a login error gets here; the app is already on its way to the login screen.
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  function change(next) {
    setPreferences(next)
    setStatus('idle')
  }

  async function save() {
    setStatus('saving')
    try {
      const me = await api.savePreferences(preferences)
      setPreferences({ ...EMPTY_PREFERENCES, ...me.preferences })
      setStatus('saved')
    } catch (err) {
      setStatus(err instanceof AuthError ? 'idle' : 'failed')
    }
  }

  return (
    <Screen>
      <BackLink to="/app" />
      <PageHeader
        title="Food preferences"
        subtitle="Meal plans keep out your allergies and diet, and lean toward cuisines you like."
      />

      <section aria-label="Notifications">
        <SectionTitle>Notifications</SectionTitle>
        <NotifySetting />
      </section>

      {preferences &&
        SECTIONS.map((section) => (
          <section key={section.key} aria-label={section.heading}>
            <SectionTitle>{section.heading}</SectionTitle>
            <PreferenceFields section={section} value={preferences} onChange={change} />
          </section>
        ))}
      <p className="mt-4 text-xs text-ink-muted">{ALLERGY_NOTE}</p>

      <div className="mt-auto flex flex-col gap-3 pt-8">
        {status === 'saved' && (
          <p role="status" className="text-sm text-ink-muted">
            Saved. Your next meal plan will use these.
          </p>
        )}
        {status === 'failed' && (
          <p role="alert" className="text-sm text-urgent-fg">
            That didn&apos;t save. Check your connection and try again.
          </p>
        )}
        <Button disabled={!preferences || status === 'saving'} onClick={save}>
          Save
        </Button>
      </div>
    </Screen>
  )
}
