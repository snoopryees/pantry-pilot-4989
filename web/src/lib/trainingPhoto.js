// Sharing a checked haul photo with the grocery detector's training set (POST /training/photos).
// The photo is shrunk on the phone first, so a 12 MP shot doesn't take long to upload on mobile
// data. Drawing it on a canvas also drops its EXIF data (the API strips it again anyway).
import { api } from '../api/client'

const MAX_SIDE = 1280 // the API keeps photos at this size

const clamp01 = (v) => Math.min(1, Math.max(0, v))

/** A box from the screen ({ label, box: { x, y, w, h } }) -> the API's { label, x, y, w, h }. */
export function toTrainingBox({ label, box }) {
  const x = clamp01(box.x)
  const y = clamp01(box.y)
  return { label, x, y, w: clamp01(box.x + box.w) - x, h: clamp01(box.y + box.h) - y }
}

/** The photo as a JPEG at most MAX_SIDE on its long side. Falls back to the original. */
export async function shrinkPhoto(photo) {
  try {
    const bitmap = await createImageBitmap(photo)
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bitmap.width * scale)
    canvas.height = Math.round(bitmap.height * scale)
    canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    bitmap.close?.()
    const small = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85))
    return small ?? photo
  } catch {
    return photo
  }
}

/**
 * Send the photo with its boxes after the user's fixes (`boxes`, only labelled ones) and the
 * detector's own (`detected`), so the team can see what it got wrong. Never throws: sharing is
 * a bonus, and the pantry is already saved by then.
 */
export async function shareTrainingPhoto({ photo, boxes, detected }) {
  try {
    const convert = (list) => list.map(toTrainingBox).filter((b) => b.w > 0 && b.h > 0)
    const labels = convert(boxes.filter((b) => b.label))
    await api.uploadTrainingPhoto(await shrinkPhoto(photo), labels, convert(detected))
    return true
  } catch (err) {
    if (import.meta.env.DEV) console.warn('[training] photo not shared:', err.message)
    return false
  }
}
