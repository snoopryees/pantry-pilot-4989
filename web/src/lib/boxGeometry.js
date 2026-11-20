// Box maths for HaulPhotoEditor. Boxes are { x, y, w, h }: the top-left corner and size, 0-1 of
// the photo.

const MIN_SIZE = 0.03 // smallest box side, as a fraction of the photo
const NEW_SIZE = 0.2 // a new box's width, as a fraction of the photo

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))

/** Move a box by (dx, dy), keeping it on the photo. */
export function moveBox(box, dx, dy) {
  return { ...box, x: clamp(box.x + dx, 0, 1 - box.w), y: clamp(box.y + dy, 0, 1 - box.h) }
}

/** Drag one corner of a box by (dx, dy). The opposite corner stays put. */
export function resizeBox(box, corner, dx, dy) {
  let x1 = box.x
  let y1 = box.y
  let x2 = box.x + box.w
  let y2 = box.y + box.h
  if (corner.includes('w')) x1 = clamp(x1 + dx, 0, x2 - MIN_SIZE)
  if (corner.includes('e')) x2 = clamp(x2 + dx, x1 + MIN_SIZE, 1)
  if (corner.includes('n')) y1 = clamp(y1 + dy, 0, y2 - MIN_SIZE)
  if (corner.includes('s')) y2 = clamp(y2 + dy, y1 + MIN_SIZE, 1)
  return { x: x1, y: y1, w: x2 - x1, h: y2 - y1 }
}

/** A square-looking box centred on (x, y), for a photo `aspect` (width / height) wide. */
export function newBoxAt(x, y, aspect = 1) {
  const w = NEW_SIZE
  const h = Math.min(1, NEW_SIZE * aspect)
  return { x: clamp(x - w / 2, 0, 1 - w), y: clamp(y - h / 2, 0, 1 - h), w, h }
}
