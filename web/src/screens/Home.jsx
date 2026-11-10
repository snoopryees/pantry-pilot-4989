import { useState } from 'react'
import { Link } from 'react-router'
import { LockupCompact } from '../components/Brand'
import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { Screen, SectionTitle } from '../components/Screen'
import { pantryStats } from '../data/mock'
import { expiryLabel, expiryVariant, formatLongDate } from '../lib/expiry'
import { byBestBefore, daysLeft, summarize, usePantry } from '../lib/usePantry'

// 01 Home
export default function Home({ demo = false }) {
  const [today] = useState(() => new Date())
  const pantry = usePantry({ demo })
  const items = pantry ?? []
  const stats = demo ? pantryStats : summarize(items)
  const useSoon = [...items].sort(byBestBefore).slice(0, 3)
  const expiring =
    stats.expiringSoon === 1 ? '1 item expires' : `${stats.expiringSoon} items expire`

  return (
    <Screen withTabBar>
      <header className="mb-4 flex flex-col items-start gap-1.5">
        <LockupCompact size={28} />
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

      <div className="mt-auto pt-4">
        <Button to="/app/scan">Scan a receipt</Button>
      </div>
    </Screen>
  )
}

const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1)
