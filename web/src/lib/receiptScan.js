import { useEffect, useSyncExternalStore } from 'react'
import { api, AuthError } from '../api/client'

/**
 * The receipt being read in the background (POST /receipts/scans), shared by every screen:
 * the scan screen starts it, ReceiptScanBanner shows it, Review receipt resolves it once it's
 * saved. While it's "reading" it's polled every few seconds; the API only sends a "receipt
 * ready" push when the app hasn't polled for a while (it's closed), so an open app isn't pinged.
 */

let pollMs = 2500
const GIVE_UP_AFTER = 4 // failed polls in a row (offline, signed out, scan gone) before dropping it

let current = null // { id, status: 'reading' | 'ready' | 'failed', receipt, error }
let timer = null
let failures = 0
let restored = false
// Scans saved or dismissed on this device. The API is told too, but a "latest scan" request sent
// before it heard (Review receipt opened from a push, then straight to Pantry) can still bring
// the scan back, so it's ignored here.
const resolved = new Set()
const listeners = new Set()

function emit() {
  listeners.forEach((listener) => listener())
}

function schedule() {
  clearTimeout(timer)
  if (current?.status === 'reading') timer = setTimeout(poll, pollMs)
}

async function poll() {
  const id = current?.id
  if (!id) return
  try {
    const scan = await api.getReceiptScan(id)
    failures = 0
    if (current?.id === id) setScan(scan)
  } catch (err) {
    if (current?.id !== id) return
    if (err instanceof AuthError || ++failures >= GIVE_UP_AFTER) return clearScan()
    schedule()
  }
}

/** Track this scan (a new one replaces any other) and poll it while it's being read. */
export function setScan(scan) {
  if (resolved.has(scan?.id)) return
  current = scan
  emit()
  schedule()
}

export function clearScan() {
  clearTimeout(timer)
  current = null
  failures = 0
  emit()
}

/** Saved to the pantry or dismissed: stop showing it, here and on the user's other devices. */
export async function resolveScan(id = current?.id) {
  if (!id) return
  resolved.add(id)
  if (current?.id === id) clearScan()
  await api.resolveReceiptScan(id).catch(() => {})
}

/** After a reload (or on another device), bring back a scan that's still waiting for review. */
async function restore() {
  if (restored) return
  restored = true
  try {
    const scan = await api.latestReceiptScan()
    if (scan?.id && !current && !resolved.has(scan.id)) setScan(scan)
  } catch {
    // No API, or signed out: nothing to bring back.
  }
}

const subscribe = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useReceiptScan() {
  useEffect(() => {
    restore()
  }, [])
  return useSyncExternalStore(subscribe, () => current)
}

/** Signing out: forget this person's scan, and look again for the next person's. */
export function forgetReceiptScan() {
  clearScan()
  restored = false
}

/** Tests: start clean and poll quickly. */
export function resetReceiptScanForTest(ms = 2500) {
  forgetReceiptScan()
  resolved.clear()
  pollMs = ms
}
