import { useState } from 'react'
import ItemRow from '../components/ItemRow'
import { PageHeader, Screen, SectionTitle } from '../components/Screen'
import { pantryItems, pantryStats } from '../data/mock'
import { daysUntil, expiryLabel, expiryVariant } from '../lib/expiry'

const FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'fridge', label: 'Fridge' },
  { id: 'freezer', label: 'Freezer' },
  { id: 'pantry', label: 'Pantry' },
]

const GROUPS = [
  { title: 'Expiring in 3 days', test: (d) => d <= 3 },
  { title: 'This week', test: (d) => d > 3 && d <= 7 },
  { title: 'Later', test: (d) => d > 7 },
]

// 05 Pantry
export default function Pantry() {
  const [filter, setFilter] = useState('all')

  const items = pantryItems
    .filter((i) => filter === 'all' || i.storage === filter)
    .map((i) => ({ ...i, days: daysUntil(i.bestBefore) }))
    .sort((a, b) => a.days - b.days)

  return (
    <Screen withTabBar>
      <PageHeader
        title="Pantry"
        subtitle={`${pantryStats.items} items · best-before estimates from USDA FoodKeeper`}
      />

      <div role="tablist" aria-label="Storage" className="flex gap-2">
        {FILTERS.map(({ id, label }) => (
          <button
            key={id}
            role="tab"
            aria-selected={filter === id}
            onClick={() => setFilter(id)}
            className={`rounded-full border px-4 py-1.5 text-sm font-medium ${
              filter === id
                ? 'border-primary bg-primary text-white'
                : 'border-line bg-surface text-ink'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {GROUPS.map(({ title, test }) => {
        const group = items.filter((i) => test(i.days))
        if (group.length === 0) return null
        return (
          <section key={title}>
            <SectionTitle>{title}</SectionTitle>
            <ul className="flex flex-col gap-2">
              {group.map((item) => (
                <li key={item.id}>
                  <ItemRow
                    name={item.name}
                    note={item.note}
                    chip={{ variant: expiryVariant(item.days), label: expiryLabel(item.days) }}
                  />
                </li>
              ))}
            </ul>
          </section>
        )
      })}

      <p className="mt-8 text-xs text-ink-muted">
        Best-before guidance only, not a food-safety guarantee.
      </p>
    </Screen>
  )
}
