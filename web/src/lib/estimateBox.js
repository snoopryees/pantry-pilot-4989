// Guessing the box for a food the user taps on a haul photo, so they only have to nudge it:
// 1. a weak detection (a "hint") under the tap: its box, and its names as the likely foods;
// 2. otherwise the patch of similar colour around the tap, like a lemon on a grey counter;
// 3. otherwise nothing, and the caller puts down its standard square.
// Boxes are { x, y, w, h }, 0–1 of the photo.

/** How much a hint may overlap a box that's already there before it counts as that food. */
const TAKEN_IOU = 0.5
const PIXELS_SIDE = 160 // the photo is shrunk to this for the colour search: fast, and enough
const COLOUR_TOLERANCE = 40 // RGB distance from the tapped colour still counted as the same food
const MIN_AREA = 0.002 // smaller than this: a speck, not the food (fraction of the photo)
const MAX_AREA = 0.4 // bigger than this: the tap was on the background
const PAD = 0.01 // a little room around the colour patch

function iou(a, b) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  if (w <= 0 || h <= 0) return 0
  return (w * h) / (a.w * a.h + b.w * b.h - w * h)
}

const contains = (box, { x, y }) =>
  x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h

/**
 * The most confident hint under `point` that isn't a box already on the photo.
 * @returns {{ box: object, labels: string[] } | null} `labels`: the names of the hints on that
 *   spot, most likely first.
 */
export function hintAt(hints = [], point, existing = []) {
  const free = hints
    .filter((h) => contains(h.box, point))
    .filter((h) => existing.every((b) => iou(b, h.box) <= TAKEN_IOU))
    .sort((a, b) => b.confidence - a.confidence)
  if (free.length === 0) return null
  const [best] = free
  const same = free.filter((h) => iou(h.box, best.box) > TAKEN_IOU)
  const labels = [...new Set(same.flatMap((h) => [h.label, ...(h.alternatives ?? [])]))]
  return { box: best.box, labels }
}

/**
 * The bounding box of the patch of similar colour around `point`, grown pixel by pixel from it.
 * @param {{ data: Uint8ClampedArray, width: number, height: number }} pixels RGBA
 * @returns {object | null} null when the patch is a speck or most of the photo (no clear food)
 */
export function regionAt(pixels, point) {
  const { data, width, height } = pixels
  const sx = Math.min(width - 1, Math.max(0, Math.floor(point.x * width)))
  const sy = Math.min(height - 1, Math.max(0, Math.floor(point.y * height)))

  // The colour under the finger: the average of a small square, so one odd pixel doesn't decide.
  let r = 0
  let g = 0
  let b = 0
  let n = 0
  for (let y = Math.max(0, sy - 2); y <= Math.min(height - 1, sy + 2); y++) {
    for (let x = Math.max(0, sx - 2); x <= Math.min(width - 1, sx + 2); x++) {
      const i = (y * width + x) * 4
      r += data[i]
      g += data[i + 1]
      b += data[i + 2]
      n++
    }
  }
  r /= n
  g /= n
  b /= n
  const limit = COLOUR_TOLERANCE * COLOUR_TOLERANCE
  const alike = (p) => {
    const i = p * 4
    const dr = data[i] - r
    const dg = data[i + 1] - g
    const db = data[i + 2] - b
    return dr * dr + dg * dg + db * db <= limit
  }

  const tooBig = MAX_AREA * width * height
  const seen = new Uint8Array(width * height)
  const queue = new Int32Array(width * height)
  let head = 0
  let tail = 0
  queue[tail++] = sy * width + sx
  seen[sy * width + sx] = 1
  let minX = sx
  let maxX = sx
  let minY = sy
  let maxY = sy
  while (head < tail) {
    if (tail > tooBig) return null
    const p = queue[head++]
    const x = p % width
    const y = (p - x) / width
    if (x < minX) minX = x
    if (x > maxX) maxX = x
    if (y < minY) minY = y
    if (y > maxY) maxY = y
    const next = [
      x > 0 && p - 1,
      x < width - 1 && p + 1,
      y > 0 && p - width,
      y < height - 1 && p + width,
    ]
    for (const q of next) {
      if (q === false || seen[q] || !alike(q)) continue
      seen[q] = 1
      queue[tail++] = q
    }
  }
  if (tail < MIN_AREA * width * height) return null

  const x1 = Math.max(0, minX / width - PAD)
  const y1 = Math.max(0, minY / height - PAD)
  const x2 = Math.min(1, (maxX + 1) / width + PAD)
  const y2 = Math.min(1, (maxY + 1) / height + PAD)
  return { x: x1, y: y1, w: x2 - x1, h: y2 - y1 }
}

/** The photo shrunk to PIXELS_SIDE on its long side, as RGBA pixels, or null if it can't be read. */
export async function photoPixels(photo) {
  try {
    const bitmap = await createImageBitmap(photo)
    const scale = Math.min(1, PIXELS_SIDE / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(bitmap.width * scale))
    canvas.height = Math.max(1, Math.round(bitmap.height * scale))
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    bitmap.close?.()
    return ctx.getImageData(0, 0, canvas.width, canvas.height)
  } catch {
    return null
  }
}

/**
 * The box (and likely names) for a tap at `point`: a hint first, then the colour patch.
 * @returns {{ box: object, labels: string[], from: 'detector' | 'colour' } | null}
 */
export function estimateBox({ point, hints, pixels, existing }) {
  const hint = hintAt(hints, point, existing)
  if (hint) return { ...hint, from: 'detector' }
  const box = pixels && regionAt(pixels, point)
  return box ? { box, labels: [], from: 'colour' } : null
}
