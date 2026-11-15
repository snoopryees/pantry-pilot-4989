// Thin wrapper around the FastAPI backend (see /api). In dev, Vite proxies /api to localhost:8000.
// Calls that the backend doesn't support yet fall back to mock data so the UI keeps working.
// Every call sends the Supabase access token, so the API knows whose pantry it is.
import * as mock from '../data/mock'
import { supabase } from '../lib/supabase'

const BASE = import.meta.env.VITE_API_BASE ?? '/api'

/** The API said the login is missing or expired. Never replaced with mock data. */
export class AuthError extends Error {}

async function authHeader() {
  const { data } = (await supabase?.auth.getSession()) ?? { data: {} }
  const token = data.session?.access_token
  return token ? { Authorization: `Bearer ${token}` } : {}
}

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers: {
      ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(await authHeader()),
    },
  })
  if (res.status === 401) {
    // Signing out makes RequireAuth send the user to the login screen.
    await supabase?.auth.signOut({ scope: 'local' })
    throw new AuthError('Your login expired. Sign in again.')
  }
  if (!res.ok) throw new Error(`${options.method ?? 'GET'} ${path} failed: ${res.status}`)
  return res.json()
}

async function withMock(fn, fallback) {
  try {
    return await fn()
  } catch (err) {
    if (err instanceof AuthError) throw err
    if (import.meta.env.DEV) console.warn('[api] using mock data:', err.message)
    return fallback
  }
}

/** The API sends "YYYY-MM-DD". Building a local date stops it shifting a day in our timezone. */
function localDate(value) {
  if (!value) return null
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day)
}

const toPantryItem = (item) => ({
  ...item,
  bestBefore: localDate(item.bestBefore),
  purchasedOn: localDate(item.purchasedOn),
})

export const api = {
  health: () => request('/health'),

  /** Upload a receipt photo. Resolves to the parsed receipt for the review screen. */
  uploadReceipt: (file) => {
    const body = new FormData()
    body.append('image', file)
    return withMock(() => request('/receipts', { method: 'POST', body }), mock.receiptResult)
  },

  getPantry: () =>
    withMock(() => request('/pantry').then((items) => items.map(toPantryItem)), mock.pantryItems),

  // Writes have no mock fallback: a failed save must not look like it worked.
  addPantryItem: (item) =>
    request('/pantry', { method: 'POST', body: JSON.stringify(item) }).then(toPantryItem),

  /** Only the fields in `changes` are updated. */
  updatePantryItem: (id, changes) =>
    request(`/pantry/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(changes),
    }).then(toPantryItem),

  freezePantryItem: (id) =>
    request(`/pantry/${encodeURIComponent(id)}/freeze`, { method: 'POST' }).then(toPantryItem),

  thawPantryItem: (id) =>
    request(`/pantry/${encodeURIComponent(id)}/thaw`, { method: 'POST' }).then(toPantryItem),

  /** @param {'used' | 'tossed' | 'kept'} outcome The check-in answer. */
  logPantryItem: (id, outcome) =>
    request(`/pantry/${encodeURIComponent(id)}/log`, {
      method: 'POST',
      body: JSON.stringify({ outcome }),
    }).then(toPantryItem),

  /**
   * The AI planner's suggestions for this week. No mock fallback: made-up meals would look like a
   * real plan, so a failure (no AI reachable, offline) shows an error on the Meals screen instead.
   */
  getPlan: () => request('/plan'),

  /** { onboarded, preferences }. `onboarded` is false until the first-sign-in prompt is saved. */
  getMe: () => withMock(() => request('/me'), mock.me),

  /** Replaces all of the user's food preferences (and finishes onboarding). Resolves to `me`. */
  savePreferences: (preferences) =>
    request('/me/preferences', { method: 'PUT', body: JSON.stringify(preferences) }),
}
