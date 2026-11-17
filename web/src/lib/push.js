// Web Push for the daily "items are past best-before" notification (api/app/notify.py).
// The service worker's push handlers are in public/push-sw.js.
import { api, AuthError } from '../api/client'
import { isStandalone } from './install'

/** iPhone and iPad (iPadOS says it's a Mac but has touch). */
export function isIos() {
  const { userAgent, maxTouchPoints } = window.navigator
  return /iPad|iPhone|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1)
}

// The built app registers its service worker after the page loads, so on a first visit it can
// still be on its way. Wait this long for it before deciding there isn't one.
const WAIT_FOR_WORKER_MS = 10_000

/** The service worker, or null where there isn't one (dev server, unsupported browser). */
async function registration() {
  if (!('serviceWorker' in navigator)) return null
  const existing = await navigator.serviceWorker.getRegistration()
  if (existing) return existing
  // `npm run dev` has no service worker (devOptions.enabled is false in vite.config.js).
  if (import.meta.env.DEV) return null
  const timeout = new Promise((resolve) => setTimeout(() => resolve(null), WAIT_FOR_WORKER_MS))
  return Promise.race([navigator.serviceWorker.ready, timeout])
}

/** The key as bytes, for pushManager.subscribe (it's base64url text on the wire). */
function keyBytes(base64url) {
  const base64 = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4))
    .replace(/-/g, '+')
    .replace(/_/g, '/')
  return Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))
}

/**
 * Where this device stands:
 * - 'install': iOS outside the installed app (Safari only allows push from a home-screen app)
 * - 'dev': the dev server, which has no service worker (use npm run build && npm run preview)
 * - 'unsupported': no push here (an old browser)
 * - 'denied': the user blocked notifications for this site in the browser's settings
 * - 'on' / 'off'
 */
export async function pushStatus() {
  if (isIos() && !isStandalone()) return 'install'
  const supported = 'serviceWorker' in navigator && 'PushManager' in window
  if (!supported || !('Notification' in window)) return 'unsupported'
  const reg = await registration()
  if (!reg?.pushManager) return import.meta.env.DEV ? 'dev' : 'unsupported'
  if (Notification.permission === 'denied') return 'denied'
  const subscription = await reg.pushManager.getSubscription()
  return subscription && Notification.permission === 'granted' ? 'on' : 'off'
}

/**
 * Turn notifications on. Call it straight from a tap: Safari only shows the permission question
 * for a user gesture, so nothing is awaited before it. Resolves to the new status.
 */
export async function enablePush() {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') return permission === 'denied' ? 'denied' : 'off'

  const reg = await registration()
  const key = await step('Getting the key from the API', api.getPushKey())
  let subscription = await reg.pushManager.getSubscription()
  // A subscription made with an older key can't be sent to with the current one.
  if (subscription && !sameKey(subscription, key)) {
    await subscription.unsubscribe()
    subscription = null
  }
  subscription ??= await step(
    "The browser's push service",
    reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) }),
  )
  await step('Saving this device', api.savePushSubscription(subscription.toJSON()))
  return 'on'
}

/** Turn notifications off for this device. */
export async function disablePush() {
  const subscription = await (await registration())?.pushManager.getSubscription()
  if (subscription) {
    await api.deletePushSubscription(subscription.endpoint)
    await subscription.unsubscribe()
  }
  return 'off'
}

/** Which step failed, so the setting can say more than "that didn't work". */
export class PushStepError extends Error {
  constructor(label, cause) {
    super(`${label} failed: ${cause?.message || cause}`, { cause })
    this.label = label
  }
}

async function step(label, promise) {
  try {
    return await promise
  } catch (err) {
    if (err instanceof AuthError) throw err
    throw new PushStepError(label, err)
  }
}

function sameKey(subscription, key) {
  const current = subscription.options?.applicationServerKey
  if (!current) return true
  const bytes = new Uint8Array(current)
  const wanted = keyBytes(key)
  return bytes.length === wanted.length && bytes.every((b, i) => b === wanted[i])
}
