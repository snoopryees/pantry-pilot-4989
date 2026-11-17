import { useEffect, useState, useSyncExternalStore } from 'react'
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

/** Items past their best-before date, oldest first. Freezer food is left out: it keeps. */
export const expiredItems = (items) =>
  items.filter((item) => item.storage !== 'freezer' && (daysLeft(item) ?? 0) < 0).sort(byBestBefore)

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

// One copy of the pantry shared by every screen, so switching tabs shows it straight away
// instead of loading it again. It lives in memory only: a reload starts fresh.

/** A copy younger than this is shown without asking the API again. */
const FRESH_MS = 30_000

// owner: whose pantry this is. version: bumped by every local change, so a fetch that started
// before a save can't overwrite it with older data.
let store = { owner: null, items: null, fetchedAt: 0, version: 0 }
let inFlight = null
const listeners = new Set()

function setStore(changes) {
  store = { ...store, ...changes }
  for (const listener of listeners) listener()
}

const subscribe = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
const getItems = () => store.items

/**
 * Fetch the pantry into the shared copy, unless a fresh one is already there. Screens call this
 * when they open, and the app calls it right after sign-in so the first screen has it sooner.
 * Calls made while a fetch is running share that fetch.
 */
export function loadPantry({ force = false } = {}) {
  if (inFlight) return inFlight
  if (!force && store.items && Date.now() - store.fetchedAt < FRESH_MS) {
    return Promise.resolve(store.items)
  }
  const { owner, version } = store
  const request = api
    .getPantry()
    .then((items) => {
      if (store.owner === owner && store.version === version) {
        setStore({ items, fetchedAt: Date.now() })
      }
      return store.items
    })
    .finally(() => {
      if (inFlight === request) inFlight = null
    })
  inFlight = request
  return request
}

/** Change the shared copy after a save. Takes a new list or an updater, like setState. */
export function setPantryItems(update) {
  const items = typeof update === 'function' ? update(store.items) : update
  setStore({ items, version: store.version + 1 })
}

/** Forget the cached pantry. */
export function clearPantryCache() {
  inFlight = null
  setStore({ items: null, fetchedAt: 0, version: store.version + 1 })
}

/** AuthProvider calls this on every session change, so nobody sees the last user's pantry. */
export function setPantryOwner(userId) {
  if (userId === store.owner) return
  clearPantryCache()
  setStore({ owner: userId })
}

/**
 * [items, setItems]: the current pantry items, or null while they first load. A cached copy shows
 * at once and is refreshed in the background when it's older than FRESH_MS.
 * `demo` keeps the mock data, for the phone mockups on the landing page.
 */
export function usePantry({ demo = false } = {}) {
  const [demoItems, setDemoItems] = useState(pantryItems)
  const items = useSyncExternalStore(subscribe, getItems)

  useEffect(() => {
    if (demo) return
    // Only a login error gets here; the app is already on its way to the login screen.
    loadPantry().catch(() => {})
  }, [demo])

  return demo ? [demoItems, setDemoItems] : [items, setPantryItems]
}
