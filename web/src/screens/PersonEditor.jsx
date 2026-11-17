import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { AuthError, api } from '../api/client'
import Button from '../components/Button'
import PreferenceFields from '../components/PreferenceFields'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { ALLERGY_NOTE, EMPTY_PREFERENCES, SECTIONS } from '../data/preferences'
import { useAuth } from '../lib/authContext'
import { forgetPlan } from '../lib/household'

const NAME_MAX = 40 // same limit as the API's MemberName

/**
 * One person's allergies, diet and favourite cuisines, from the Profile tab.
 * /app/profile/you is the account holder (the answers from the first-sign-in prompt),
 * /app/profile/members/new adds a family member, and /app/profile/members/:memberId edits one.
 * Saving forgets the meal plan, so the next one fits everyone's rules.
 */
export default function PersonEditor() {
  const { memberId } = useParams()
  const isYou = memberId === undefined
  const isNew = memberId === 'new'
  const navigate = useNavigate()
  const { session } = useAuth()
  const [person, setPerson] = useState(isNew ? { ...EMPTY_PREFERENCES, name: '' } : null)
  const [missing, setMissing] = useState(false)
  const [status, setStatus] = useState('idle') // idle | saving | failed
  const [confirmRemove, setConfirmRemove] = useState(false)

  useEffect(() => {
    if (isNew) return undefined
    let active = true
    api
      .getMe()
      .then((me) => {
        if (!active) return
        const found = isYou ? me.preferences : me.members?.find((m) => m.id === memberId)
        if (found) setPerson({ ...EMPTY_PREFERENCES, ...found })
        else setMissing(true)
      })
      // Only a login error gets here; the app is already on its way to the login screen.
      .catch(() => {})
    return () => {
      active = false
    }
  }, [isNew, isYou, memberId])

  function change(next) {
    setPerson(next)
    setStatus('idle')
  }

  async function run(action) {
    setStatus('saving')
    try {
      await action()
      forgetPlan(session)
      navigate('/app/profile')
    } catch (err) {
      setStatus(err instanceof AuthError ? 'idle' : 'failed')
    }
  }

  function save() {
    const { allergies, customAllergies, diets, cuisines } = person
    const preferences = { allergies, customAllergies, diets, cuisines }
    if (isYou) return run(() => api.savePreferences(preferences))
    const member = { ...preferences, name: person.name.trim() }
    return run(() => (isNew ? api.addMember(member) : api.updateMember(memberId, member)))
  }

  const title = isYou ? 'Your food preferences' : isNew ? 'Add a family member' : person?.name
  const nameMissing = !isYou && !person?.name.trim()

  if (missing) {
    return (
      <Screen>
        <BackLink to="/app/profile" />
        <PageHeader title="Not found" subtitle="This person isn't in your household any more." />
      </Screen>
    )
  }

  return (
    <Screen>
      <BackLink to="/app/profile" />
      <PageHeader
        title={title ?? 'Loading…'}
        subtitle={
          isYou
            ? 'Meal plans keep out your allergies and diet, and lean toward cuisines you like.'
            : 'Their allergies and diet apply to every meal plan, and their favourite cuisines count too.'
        }
      />

      {person && !isYou && (
        <div className="mb-2 flex flex-col gap-1.5">
          <label htmlFor="member-name" className="text-[15px] font-semibold">
            Name
          </label>
          <input
            id="member-name"
            value={person.name}
            maxLength={NAME_MAX}
            autoComplete="off"
            placeholder="e.g. Sam"
            onChange={(e) => change({ ...person, name: e.target.value })}
            className="rounded-button border border-line bg-surface px-4 py-3 text-base text-ink placeholder:text-ink-muted focus:border-primary focus:outline-none"
          />
        </div>
      )}

      {person &&
        SECTIONS.map((section) => (
          <section key={section.key} aria-label={section.heading}>
            <SectionTitle>{section.heading}</SectionTitle>
            <PreferenceFields section={section} value={person} onChange={change} />
          </section>
        ))}
      <p className="mt-4 text-xs text-ink-muted">{ALLERGY_NOTE}</p>

      <div className="mt-auto flex flex-col gap-3 pt-8">
        {status === 'failed' && (
          <p role="alert" className="text-sm text-urgent-fg">
            That didn&apos;t save. Check your connection and try again.
          </p>
        )}
        <Button disabled={!person || nameMissing || status === 'saving'} onClick={save}>
          {isNew ? 'Add to household' : 'Save'}
        </Button>

        {person && !isYou && !isNew && !confirmRemove && (
          <Button variant="secondary" onClick={() => setConfirmRemove(true)}>
            Remove from household
          </Button>
        )}
        {confirmRemove && (
          <div
            role="group"
            aria-label="Confirm remove"
            className="rounded-card border border-line bg-surface p-4"
          >
            <p className="text-sm">
              Remove {person.name}? Their allergies and diet will no longer shape meal plans.
            </p>
            <div className="mt-3 flex gap-2">
              <Button
                variant="secondary"
                className="flex-1"
                onClick={() => setConfirmRemove(false)}
              >
                Keep
              </Button>
              <Button
                className="flex-1"
                disabled={status === 'saving'}
                onClick={() => run(() => api.removeMember(memberId))}
              >
                Remove
              </Button>
            </div>
          </div>
        )}
      </div>
    </Screen>
  )
}
