// Thin wrapper around the FastAPI backend (see /api). In dev, Vite proxies /api to localhost:8000.
// Calls that the backend doesn't support yet fall back to mock data so the UI keeps working.
import * as mock from '../data/mock'

const BASE = import.meta.env.VITE_API_BASE ?? '/api'

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: options.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) throw new Error(`${options.method ?? 'GET'} ${path} failed: ${res.status}`)
  return res.json()
}

async function withMock(fn, fallback) {
  try {
    return await fn()
  } catch (err) {
    if (import.meta.env.DEV) console.warn('[api] using mock data:', err.message)
    return fallback
  }
}

export const api = {
  health: () => request('/health'),

  /** Upload a receipt photo. Resolves to the parsed receipt for the review screen. */
  uploadReceipt: (file) => {
    const body = new FormData()
    body.append('image', file)
    return withMock(() => request('/receipts', { method: 'POST', body }), mock.receiptResult)
  },

  getPantry: () => withMock(() => request('/pantry'), mock.pantryItems),

  // Writes have no mock fallback: a failed save must not look like it worked.
  addPantryItem: (item) => request('/pantry', { method: 'POST', body: JSON.stringify(item) }),

  /** Only the fields in `changes` are updated. */
  updatePantryItem: (id, changes) =>
    request(`/pantry/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(changes),
    }),

  /** @param {'used' | 'tossed' | 'kept'} outcome The check-in answer. */
  logPantryItem: (id, outcome) =>
    request(`/pantry/${encodeURIComponent(id)}/log`, {
      method: 'POST',
      body: JSON.stringify({ outcome }),
    }),

  getPlan: () => withMock(() => request('/plan'), mock.mealPlan),
}
