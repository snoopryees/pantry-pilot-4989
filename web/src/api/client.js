// Thin wrapper around the FastAPI backend (see /api). In dev, Vite proxies /api to localhost:8000.
// Calls that the backend doesn't support yet fall back to mock data so the UI keeps working.
// Every call sends the Supabase access token, so the API knows whose pantry it is.
import * as mock from '../data/mock'
import { supabase } from '../lib/supabase'

const BASE = import.meta.env.VITE_API_BASE || '/api'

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
  if (!res.ok) {
    const error = new Error(`${options.method ?? 'GET'} ${path} failed: ${res.status}`)
    error.status = res.status // e.g. 503: the API is up but its LLM can't be reached
    throw error
  }
  return res.status === 204 ? null : res.json()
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

/** A local Date as "YYYY-MM-DD" for the API (toISOString would use UTC and can change the day). */
export function isoDate(date) {
  if (!date) return null
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

const toPantryItem = (item) => ({
  ...item,
  bestBefore: localDate(item.bestBefore),
  purchasedOn: localDate(item.purchasedOn),
})

const toReceiptLine = (line) => ({ ...line, bestBefore: localDate(line.bestBefore) })

const toReceipt = (receipt) => ({
  ...receipt,
  purchasedOn: localDate(receipt.purchasedOn),
  needsReview: receipt.needsReview.map(toReceiptLine),
  matched: receipt.matched.map(toReceiptLine),
})

const toScan = (scan) => ({ ...scan, receipt: scan.receipt && toReceipt(scan.receipt) })

const toShopping = (value) => ({
  ...value,
  shoppingOn: localDate(value.shoppingOn),
  nextTrip: localDate(value.nextTrip),
  lastTrip: localDate(value.lastTrip),
})

function toMealPlan(plan) {
  // Anything that isn't a plan (an older API, a proxy error page) shows the Meals screen's error.
  if (!Array.isArray(plan?.meals))
    throw new Error('GET /plan returned something that is not a plan')
  return {
    ...plan,
    shoppingOn: localDate(plan.shoppingOn),
    extras: plan.extras ?? [],
    groceryList: plan.groceryList ?? [],
  }
}

let planInFlight = null // the planner request being waited on, shared by every caller (getPlan)

function toMe(me) {
  // Anything that isn't a profile (a proxy error page) falls back to the mock like other reads.
  if (typeof me?.preferences !== 'object' || me.preferences === null)
    throw new Error('GET /me returned something that is not a profile')
  // An API from before household members has no `members`.
  return { ...me, members: me.members ?? [] }
}

export const api = {
  health: () => request('/health'),

  /**
   * Upload a receipt photo. Resolves to the parsed receipt for the review screen. If the upload
   * fails it resolves to the mock receipt with `sample: true`, which the review screen won't save.
   */
  /**
   * Start reading a receipt in the background (lib/receiptScan.js polls it). Throws when the API
   * can't be reached, so the scan screen can fall back to uploadReceipt and its sample.
   */
  startReceiptScan: (file, corners) => {
    const body = new FormData()
    body.append('image', file)
    if (corners) body.append('corners', JSON.stringify(corners))
    return request('/receipts/scans', { method: 'POST', body }).then(toScan)
  },

  getReceiptScan: (id) => request(`/receipts/scans/${id}`).then(toScan),

  /** The newest scan not yet saved or dismissed, or null. */
  latestReceiptScan: () => request('/receipts/scans/latest').then((scan) => scan && toScan(scan)),

  resolveReceiptScan: (id) => request(`/receipts/scans/${id}/resolve`, { method: 'POST' }),

  uploadReceipt: (file, corners) => {
    const body = new FormData()
    body.append('image', file)
    // The crop set on Crop receipt: four [x, y] corners, 0–1 of the photo.
    if (corners) body.append('corners', JSON.stringify(corners))
    return withMock(() => request('/receipts', { method: 'POST', body }).then(toReceipt), {
      ...mock.receiptResult,
      sample: true,
    })
  },

  /**
   * What the on-device detector found in a haul photo -> pantry items with best-before dates.
   * Only the labels are sent, never the photo. No mock fallback: sample items would not match
   * the photo, so a failure shows Try again instead.
   */
  lookupHaul: (detections) =>
    request('/hauls', {
      method: 'POST',
      body: JSON.stringify({
        detections: detections.map(({ id, label, confidence }) => ({ id, label, confidence })),
      }),
    }).then((haul) => ({ items: haul.items.map(toReceiptLine) })),

  /**
   * The fallback when the on-device detector finds nothing: the API shows the photo to Gemini.
   * Resolves to detections shaped like the detector's ({ id, label, confidence, box }). Throws
   * when Gemini isn't set up or can't be reached (503), with no mock fallback.
   */
  identifyHaul: (photo) => {
    const body = new FormData()
    body.append('image', photo, 'haul.jpg')
    return request('/hauls/identify', { method: 'POST', body }).then((res) =>
      res.detections.map((d) => ({ ...d, alternatives: [] })),
    )
  },

  getPantry: () =>
    withMock(() => request('/pantry').then((items) => items.map(toPantryItem)), mock.pantryItems),

  /**
   * A scanned barcode's product for the add-one-item form (see mock.productLookup). An unknown
   * product resolves with `found: false`. No mock fallback: a sample product wouldn't be the one
   * scanned, so a failure shows Try again instead.
   */
  lookupProduct: (code) =>
    request(`/products/${encodeURIComponent(code)}`).then((product) => ({
      ...product,
      bestBefore: localDate(product.bestBefore),
      estimates: Object.fromEntries(
        Object.entries(product.estimates).map(([storage, date]) => [storage, localDate(date)]),
      ),
    })),

  // Writes have no mock fallback: a failed save must not look like it worked.
  addPantryItem: (item) =>
    request('/pantry', {
      method: 'POST',
      body: JSON.stringify({
        ...item,
        bestBefore: isoDate(item.bestBefore),
        purchasedOn: isoDate(item.purchasedOn),
      }),
    }).then(toPantryItem),

  /** Add several items in one go (a whole receipt). All are saved, or none are. */
  addPantryItems: (items) =>
    request('/pantry/bulk', {
      method: 'POST',
      body: JSON.stringify(
        items.map((item) => ({
          ...item,
          bestBefore: isoDate(item.bestBefore),
          purchasedOn: isoDate(item.purchasedOn),
        })),
      ),
    }).then((saved) => saved.map(toPantryItem)),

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

  /**
   * @param {'used' | 'tossed' | 'kept' | 'still_good'} outcome The check-in answer. 'still_good'
   * moves a past-date item's best-before to tomorrow.
   */
  logPantryItem: (id, outcome) =>
    request(`/pantry/${encodeURIComponent(id)}/log`, {
      method: 'POST',
      body: JSON.stringify({ outcome }),
    }).then(toPantryItem),

  /**
   * The AI planner's suggestions for this week, with the grocery list for the next trip.
   * `shoppingOn` is a Date or null. No mock fallback: made-up meals would look like a real plan,
   * so a failure (no AI reachable, offline) shows an error on the Meals screen instead.
   */
  getPlan: () => {
    // One planner run at a time. React's dev StrictMode mounts the Meals screen twice, which
    // would send two requests and run the slow AI planner twice; callers share one run instead.
    planInFlight ??= request('/plan')
      .then(toMealPlan)
      .finally(() => {
        planInFlight = null
      })
    return planInFlight
  },

  /**
   * What cooking a meal would take out of the pantry, for the user to check (nothing is saved).
   * `ingredients` is [{ name, quantity, unit }], quantity and unit null when unknown. Returns
   * [{ ingredient, itemId, itemName, action: 'subtract' | 'use_up' | 'ask', quantity, unit, left }].
   */
  cookPreview: (ingredients) =>
    request('/pantry/cook/preview', { method: 'POST', body: JSON.stringify({ ingredients }) }),

  /**
   * Takes a cooked meal's ingredients out of the pantry: [{ itemId, quantity }] takes an amount
   * off, [{ itemId, usedUp: true }] uses the item up. A write: it throws on failure, no mock.
   */
  cook: (changes) => request('/pantry/cook', { method: 'POST', body: JSON.stringify({ changes }) }),

  /**
   * How the user shops and when the next trip is (see mock.shopping). Dates are Dates or null.
   * `shoppingWeekday` is 0 for Monday, every `shoppingEveryWeeks` weeks (1 to 4). `shoppingOn`
   * is a picked date that overrides it.
   */
  getShopping: () => withMock(() => request('/me/shopping').then(toShopping), mock.shopping),

  /** Replaces the usual day and how often, the picked date (null goes back to the usual day), the
   * setting, and the basics the user is out of (left as they are when not given). */
  saveShopping: ({
    shoppingWeekday,
    shoppingEveryWeeks,
    shoppingOn,
    planWithGroceries,
    outOfStaples,
  }) =>
    request('/me/shopping', {
      method: 'PUT',
      body: JSON.stringify({
        shoppingWeekday,
        shoppingEveryWeeks: shoppingEveryWeeks ?? 1,
        shoppingOn: isoDate(shoppingOn),
        planWithGroceries,
        outOfStaples,
      }),
    }).then(toShopping),

  /** "I went shopping" today, for a trip with no receipt to scan. Resolves like getShopping. */
  markShopped: () => request('/me/shopping/done', { method: 'POST' }).then(toShopping),

  /**
   * { onboarded, preferences, members }. `onboarded` is false until the first-sign-in prompt is
   * saved. `preferences` are the user's own; `members` are the other people they cook for.
   */
  getMe: () => withMock(() => request('/me').then(toMe), mock.me),

  /** { share, photoCount }: whether checked haul photos go into the detector's training set. */
  getTrainingSettings: () => withMock(() => request('/training/settings'), mock.trainingSettings),

  saveTrainingSettings: (share) =>
    request('/training/settings', { method: 'PUT', body: JSON.stringify({ share }) }),

  /**
   * Share a checked haul photo for training. `labels` are the boxes after the user's fixes and
   * `detected` the detector's own, both [{ label, x, y, w, h }] as 0–1 of the photo.
   */
  uploadTrainingPhoto: (photo, labels, detected) => {
    const body = new FormData()
    body.append('image', photo, 'haul.jpg')
    body.append('labels', JSON.stringify(labels))
    body.append('detected', JSON.stringify(detected))
    return request('/training/photos', { method: 'POST', body })
  },

  /** Delete every photo this user shared for training. Resolves to the new settings. */
  deleteTrainingPhotos: () => request('/training/photos', { method: 'DELETE' }),

  /** The VAPID public key to subscribe with. Fails (503) while push isn't set up on the server. */
  getPushKey: () => request('/me/push/key').then((res) => res.publicKey),

  /** Save this device for the daily best-before notification. `subscription` is toJSON()'s. */
  savePushSubscription: (subscription) =>
    request('/me/push', { method: 'POST', body: JSON.stringify(subscription) }),

  deletePushSubscription: (endpoint) =>
    request('/me/push', { method: 'DELETE', body: JSON.stringify({ endpoint }) }),

  /** Replaces all of the user's food preferences (and finishes onboarding). Resolves to `me`. */
  savePreferences: (preferences) =>
    request('/me/preferences', { method: 'PUT', body: JSON.stringify(preferences) }),

  /** { days }: which meals to plan each weekday, Monday first. Dinner every day by default. */
  getMealSchedule: () => withMock(() => request('/me/meal-schedule'), mock.mealSchedule),

  /** Replaces the weekly schedule: 7 lists of 'breakfast' | 'lunch' | 'dinner'. */
  saveMealSchedule: (days) =>
    request('/me/meal-schedule', { method: 'PUT', body: JSON.stringify({ days }) }),

  /** Add a household member: { name, allergies, customAllergies, diets, cuisines }. */
  addMember: (member) => request('/me/members', { method: 'POST', body: JSON.stringify(member) }),

  /** Replaces a member's name and preferences. */
  updateMember: (id, member) =>
    request(`/me/members/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(member),
    }),

  removeMember: (id) => request(`/me/members/${encodeURIComponent(id)}`, { method: 'DELETE' }),
}
