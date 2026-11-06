import { useState } from 'react'
import { Link } from 'react-router'
import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { Screen, SectionTitle } from '../components/Screen'
import { pantryItems, pantryStats } from '../data/mock'
import { daysUntil, expiryLabel, expiryVariant, formatLongDate } from '../lib/expiry'

// 01 Home
export default function Home() {
  const [today] = useState(() => new Date())
  const useSoon = [...pantryItems].sort((a, b) => a.bestBefore - b.bestBefore).slice(0, 3)

  return (
    <Screen withTabBar>
      <header className="mb-4">
        <div className="flex items-center gap-2 text-lg font-bold text-primary">
          <img src="/logo.svg" alt="" className="size-7 rounded-md" />
          Pantry Pilot
        </div>
        <p className="mt-1.5 text-sm text-ink-muted">{formatLongDate(today)}</p>
        <h1 className="text-[28px] leading-tight font-bold">Your pantry</h1>
      </header>

      <section className="rounded-card bg-primary-soft p-4">
        <h2 className="text-lg font-semibold">
          {pantryStats.expiringSoon} items expire in the next 3 days
        </h2>
        <p className="mt-2 mb-3 text-sm text-ink-muted">
          Tonight&apos;s plan uses the spinach and chicken first.
        </p>
        <Button to="/meals">See this week&apos;s meals</Button>
      </section>

      <dl className="mt-4 grid grid-cols-3 gap-2">
        {[
          [pantryStats.items, 'items'],
          [pantryStats.expiringSoon, 'expiring soon'],
          [pantryStats.toCheck, 'to check'],
        ].map(([value, label]) => (
          <div key={label} className="rounded-card border border-line bg-surface px-4 py-3">
            <dt className="sr-only">{label}</dt>
            <dd className="text-2xl font-bold">{value}</dd>
            <dd className="text-xs text-ink-muted">{label}</dd>
          </div>
        ))}
      </dl>

      <SectionTitle
        action={
          <Link to="/pantry" className="text-sm font-medium text-primary">
            See all
          </Link>
        }
      >
        Use soon
      </SectionTitle>
      <ul className="flex flex-col gap-2">
        {useSoon.map((item) => {
          const days = daysUntil(item.bestBefore)
          return (
            <li key={item.id}>
              <ItemRow
                name={item.name}
                note={`${capitalize(item.storage)} · ${item.note}`}
                chip={{ variant: expiryVariant(days), label: expiryLabel(days) }}
              />
            </li>
          )
        })}
      </ul>

      <Button to="/scan" className="mt-6">
        Scan a receipt
      </Button>
    </Screen>
  )
}

const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1)
