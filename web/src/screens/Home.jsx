import { useState } from 'react'
import { Link } from 'react-router'
import { LockupCompact } from '../components/Brand'
import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { Screen, SectionTitle } from '../components/Screen'
import { pantryStats } from '../data/mock'
import { expiryLabel, expiryVariant, formatLongDate } from '../lib/expiry'
import { api } from '../api/client'
import { signOut, useAuth } from '../lib/authContext'
import { byBestBefore, daysLeft, keepsFor, summarize, usePantry } from '../lib/usePantry'

const FREEZE_WITHIN_DAYS = 2

function bestBeforeText(days) {
  if (days === 0) return 'Reaches its best-before date today.'
  if (days === 1) return 'Reaches its best-before date tomorrow.'
  return `Reaches its best-before date in ${days} days.`
}

function FreezeSuggestion({ item, onFrozen }) {
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  async function freeze() {
    setSaving(true)
    setFailed(false)
    try {
      onFrozen(await api.freezePantryItem(item.id))
    } catch {
      setFailed(true)
      setSaving(false)
    }
  }

  return (
    <li className="flex flex-col gap-2 rounded-card border border-line bg-surface p-4">
      <p className="text-[15px] font-semibold">{item.name}</p>
      <p className="text-sm text-ink-muted">
        {bestBeforeText(daysLeft(item))} Freeze it to keep it {keepsFor(item.freezerDays)}.
        {item.thawed && ' It was thawed in the fridge before, so it may lose some texture.'}
      </p>
      <Button variant="secondary" disabled={saving} onClick={freeze}>
        Freeze it
      </Button>
      {failed && (
        <p role="alert" className="text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}
    </li>
  )
}

// 01 Home
export default function Home({ demo = false }) {
  const { session } = useAuth()
  const [today] = useState(() => new Date())
  const [pantry, setPantry] = usePantry({ demo })
  const items = pantry ?? []
  const stats = demo ? pantryStats : summarize(items)
  const useSoon = [...items].sort(byBestBefore).slice(0, 3)
  const toFreeze = items
    .filter((item) => {
      const days = daysLeft(item)
      return item.freezerDays && days != null && days >= 0 && days <= FREEZE_WITHIN_DAYS
    })
    .sort(byBestBefore)
    .slice(0, 2)
  const replaceItem = (updated) =>
    setPantry((current) => current.map((i) => (i.id === updated.id ? updated : i)))
  const expiring =
    stats.expiringSoon === 1 ? '1 item expires' : `${stats.expiringSoon} items expire`

  return (
    <Screen withTabBar>
      <header className="mb-4 flex flex-col items-start gap-1.5">
        <div className="flex w-full items-center justify-between">
          <LockupCompact size={28} />
          {!demo && (
            <div className="flex items-center gap-4">
              <Link to="/app/settings/preferences" className="text-sm font-medium text-primary">
                Food preferences
              </Link>
              <button
                type="button"
                onClick={signOut}
                className="text-sm font-medium text-primary"
                title={session?.user.email}
              >
                Sign out
              </button>
            </div>
          )}
        </div>
        <p className="text-[13px] font-medium text-ink-muted">{formatLongDate(today)}</p>
        <h1 className="text-[26px] leading-tight font-bold">Your pantry</h1>
      </header>

      <section className="flex flex-col gap-2.5 rounded-card bg-primary-soft p-4">
        <h2 className="text-[17px] font-semibold">{expiring} in the next 3 days</h2>
        <p className="text-sm text-ink-muted">
          {demo ? "Tonight's plan uses the spinach and chicken first." : 'Plan to use these first.'}
        </p>
        <Button to="/app/meals">See this week&apos;s meals</Button>
      </section>

      <dl className="mt-4 grid grid-cols-3 gap-2">
        {[
          [stats.items, 'items'],
          [stats.expiringSoon, 'expiring soon'],
          [stats.toCheck, 'to check'],
        ].map(([value, label]) => (
          <div
            key={label}
            className="flex flex-col gap-0.5 rounded-card border border-line bg-surface px-4 py-3"
          >
            <dt className="sr-only">{label}</dt>
            <dd className="text-[22px] leading-tight font-bold">{value}</dd>
            <dd className="text-xs text-ink-muted">{label}</dd>
          </div>
        ))}
      </dl>

      {toFreeze.length > 0 && (
        <section aria-label="Freeze to save">
          <SectionTitle>Freeze to save</SectionTitle>
          <ul className="flex flex-col gap-2">
            {toFreeze.map((item) => (
              <FreezeSuggestion key={item.id} item={item} onFrozen={replaceItem} />
            ))}
          </ul>
        </section>
      )}

      <SectionTitle
        action={
          <Link to="/app/pantry" className="text-sm font-medium text-primary">
            See all
          </Link>
        }
      >
        Use soon
      </SectionTitle>
      {pantry !== null && items.length === 0 && (
        <p className="text-sm text-ink-muted">Your pantry is empty. Scan a receipt to add food.</p>
      )}
      <ul className="flex flex-col gap-2">
        {useSoon.map((item) => {
          const days = daysLeft(item)
          return (
            <li key={item.id}>
              <ItemRow
                name={item.name}
                note={[capitalize(item.storage), item.note].filter(Boolean).join(' · ')}
                chip={{ variant: expiryVariant(days), label: expiryLabel(days) }}
              />
            </li>
          )
        })}
      </ul>

      <div className="mt-auto flex flex-col gap-3 pt-4">
        <Button to="/app/scan">Scan a receipt</Button>
        <Button to="/app/scan/loose" variant="secondary">
          Add loose items
        </Button>
      </div>
    </Screen>
  )
}

const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1)
