import { useState } from 'react'
import { api } from '../api/client'
import Button from '../components/Button'
import EditItemSheet from '../components/EditItemSheet'
import ExpiredBanner from '../components/ExpiredBanner'
import ItemRow from '../components/ItemRow'
import { PageHeader, Screen, SectionTitle } from '../components/Screen'
import { pantryStats } from '../data/mock'
import { itemNote } from '../lib/amount'
import { expiryLabel, expiryVariant } from '../lib/expiry'
import { byBestBefore, daysLeft, summarize, usePantry } from '../lib/usePantry'

const FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'fridge', label: 'Fridge' },
  { id: 'freezer', label: 'Freezer' },
  { id: 'pantry', label: 'Pantry' },
]

const GROUPS = [
  { title: 'Expiring in 3 days', test: (d) => d != null && d <= 3 },
  { title: 'This week', test: (d) => d != null && d > 3 && d <= 7 },
  { title: 'Later', test: (d) => d != null && d > 7 },
  { title: 'No date yet', test: (d) => d == null },
]

// 05 Pantry. Tapping an item opens its edit sheet (best-before date, how much is left).
export default function Pantry({ demo = false }) {
  const [filter, setFilter] = useState('all')
  const [pantry, setPantry] = usePantry({ demo })
  const [thawing, setThawing] = useState(null)
  const [thawFailed, setThawFailed] = useState(false)
  const [editing, setEditing] = useState(null) // the item whose edit sheet is open
  const loading = pantry === null

  async function thaw(id) {
    setThawing(id)
    setThawFailed(false)
    try {
      const updated = await api.thawPantryItem(id)
      setPantry((current) => current.map((i) => (i.id === id ? updated : i)))
    } catch {
      setThawFailed(true)
    }
    setThawing(null)
  }

  const total = demo ? pantryStats.items : summarize(pantry ?? []).items

  const items = (pantry ?? [])
    .filter((i) => filter === 'all' || i.storage === filter)
    .sort(byBestBefore)
    .map((i) => ({ ...i, days: daysLeft(i) }))

  return (
    <Screen withTabBar>
      <PageHeader
        title="Pantry"
        subtitle={
          loading ? 'Loading…' : `${total} items · best-before estimates from USDA FoodKeeper`
        }
      />

      {!demo && <ExpiredBanner />}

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

      {!loading && items.length === 0 && (
        <p className="mt-6 text-sm text-ink-muted">Nothing here yet. Scan a receipt to add food.</p>
      )}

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
                    note={itemNote(item)}
                    chip={{ variant: expiryVariant(item.days), label: expiryLabel(item.days) }}
                    onClick={demo ? undefined : () => setEditing(item)}
                  />
                  {!demo && item.storage === 'freezer' && (
                    <Button
                      variant="secondary"
                      className="mt-1 py-2! text-sm!"
                      disabled={thawing === item.id}
                      aria-label={`Thaw ${item.name} in the fridge`}
                      onClick={() => thaw(item.id)}
                    >
                      Thaw in fridge
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )
      })}

      {thawFailed && (
        <p role="alert" className="mt-4 text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}

      <p className="mt-8 text-xs text-ink-muted">
        Best-before guidance only, not a food-safety guarantee. Tap an item to change its date or
        how much is left.
      </p>

      {editing && (
        <EditItemSheet
          item={editing}
          onClose={() => setEditing(null)}
          onSaved={(updated) => {
            setPantry((current) => current.map((i) => (i.id === updated.id ? updated : i)))
            setEditing(null)
          }}
          onRemoved={(id) => {
            setPantry((current) => current.filter((i) => i.id !== id))
            setEditing(null)
          }}
        />
      )}
    </Screen>
  )
}
