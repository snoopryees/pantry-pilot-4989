import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api/client'
import Button from '../components/Button'
import NotifySetting from '../components/NotifySetting'
import MealSchedule from '../components/MealSchedule'
import { PageHeader, Screen, SectionTitle } from '../components/Screen'
import ShoppingTrip from '../components/ShoppingTrip'
import TrainingSetting from '../components/TrainingSetting'
import { signOut, useAuth } from '../lib/authContext'
import { forgetPlan, rulesSummary } from '../lib/household'

function PersonRow({ to, name, person }) {
  return (
    <li>
      <Link
        to={to}
        className="flex items-center gap-3 rounded-row border border-line bg-surface px-3.5 py-3"
      >
        <span
          aria-hidden
          className="grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft text-base font-semibold text-primary"
        >
          {name.charAt(0).toUpperCase()}
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="truncate text-[15px] font-semibold">{name}</span>
          <span className="truncate text-[13px] text-ink-muted">{rulesSummary(person)}</span>
        </span>
        <span aria-hidden className="text-ink-muted">
          ›
        </span>
      </Link>
    </li>
  )
}

// The Profile tab: who the household cooks for (each with their own allergies, diet and cuisines),
// which meals to plan on which days, when they shop, notifications and signing out. Every meal plan has to fit everyone listed here.
export default function Profile() {
  const { session } = useAuth()
  const [me, setMe] = useState(null)

  useEffect(() => {
    let active = true
    api
      .getMe()
      .then((result) => active && setMe(result))
      // Only a login error gets here; the app is already on its way to the login screen.
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const members = me?.members ?? []
  return (
    <Screen withTabBar>
      <PageHeader title="Profile" subtitle={session?.user.email} />

      <section aria-labelledby="household-title">
        <SectionTitle>
          <span id="household-title">Household</span>
        </SectionTitle>
        <p className="-mt-2 mb-3 text-sm text-ink-muted">
          Every meal plan fits everyone here: no one&apos;s allergies, and everyone&apos;s diet.
        </p>
        {me ? (
          <ul aria-label="People you cook for" className="flex flex-col gap-2">
            <PersonRow to="/app/profile/you" name="You" person={me.preferences} />
            {members.map((member) => (
              <PersonRow
                key={member.id}
                to={`/app/profile/members/${member.id}`}
                name={member.name}
                person={member}
              />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-ink-muted">Loading your household…</p>
        )}
        <Button variant="secondary" to="/app/profile/members/new" className="mt-3">
          Add a family member
        </Button>
      </section>

      <section aria-labelledby="meals-title">
        <SectionTitle>
          <span id="meals-title">Meals to plan</span>
        </SectionTitle>
        <p className="-mt-2 mb-3 text-sm text-ink-muted">
          Tick the meals you cook at home. Plans start with tonight&apos;s dinner.
        </p>
        <MealSchedule onSaved={() => forgetPlan(session)} />
      </section>

      <section aria-labelledby="shopping-title">
        <SectionTitle>
          <span id="shopping-title">Shopping trip</span>
        </SectionTitle>
        <ShoppingTrip onSaved={() => forgetPlan(session)} />
        <p className="mt-2 text-xs text-ink-muted">
          Changes here get fresh meal suggestions next time you open Meals.
        </p>
      </section>

      <section aria-labelledby="notifications-title">
        <SectionTitle>
          <span id="notifications-title">Notifications</span>
        </SectionTitle>
        <NotifySetting />
      </section>

      <section aria-labelledby="training-title">
        <SectionTitle>
          <span id="training-title">Haul photos</span>
        </SectionTitle>
        <TrainingSetting />
      </section>

      <Button variant="secondary" className="mt-8" onClick={signOut}>
        Sign out
      </Button>
    </Screen>
  )
}
