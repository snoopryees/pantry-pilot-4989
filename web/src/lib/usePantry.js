import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { pantryItems } from '../data/mock'
import { daysUntil } from './expiry'

/** Days until an item's best-before date, or null if it doesn't have one. */
export const daysLeft = (item) => (item.bestBefore ? daysUntil(item.bestBefore) : null)

/** Soonest best-before first, with undated items last. */
export function byBestBefore(a, b) {
  if (!a.bestBefore) return b.bestBefore ? 1 : 0
  if (!b.bestBefore) return -1
  return a.bestBefore - b.bestBefore
}

export function summarize(items) {
  const dated = items.map(daysLeft).filter((days) => days != null)
  return {
    items: items.length,
    expiringSoon: dated.filter((days) => days <= 3).length,
    toCheck: items.length - dated.length,
  }
}

/** "about 9 months", for how long something keeps in the freezer. */
export function keepsFor(days) {
  if (days >= 60) return `about ${Math.round(days / 30)} months`
  if (days >= 14) return `about ${Math.round(days / 7)} weeks`
  return `about ${days} days`
}

/**
 * [items, setItems]: the current pantry items, or null while they load.
 * `demo` keeps the mock data, for the phone mockups on the landing page.
 */
export function usePantry({ demo = false } = {}) {
  const [items, setItems] = useState(demo ? pantryItems : null)

  useEffect(() => {
    if (demo) return undefined
    let active = true
    api
      .getPantry()
      .then((result) => {
        if (active) setItems(result)
      })
      // Only a login error gets here; the app is already on its way to the login screen.
      .catch(() => {})
    return () => {
      active = false
    }
  }, [demo])

  return [items, setItems]
}
