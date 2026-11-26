// Steadying the live camera's boxes from one frame to the next. Each frame's detections stand
// alone, so a food the model finds in most frames but misses in one would flicker on and off, and
// a box would jitter as the hand moves. Boxes are fractions of the frame, like the detector's.

/** A box missing from this many frames in a row is still shown, then dropped. */
export const HOLD_FRAMES = 2
/** A new box overlapping last frame's box of the same food by at least this much is that food. */
const MATCH_IOU = 0.3
/** How much of the new box to take when it matches: the rest is last frame's (less jitter). */
const FOLLOW = 0.6

function iou(a, b) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  if (w <= 0 || h <= 0) return 0
  const overlap = w * h
  return overlap / (a.w * a.h + b.w * b.h - overlap)
}

const mix = (old, now) => old + (now - old) * FOLLOW

/**
 * This frame's detections, matched to last frame's shown ones: a matched box moves part of the
 * way to its new place, and a food that disappears stays up for HOLD_FRAMES more frames.
 * @param {object[]} shown what was shown last frame (this function's previous result)
 * @param {object[]} found this frame's detections
 * @returns {object[]} what to show now; each has `missed`, the frames since it was last found
 */
export function smoothDetections(shown, found, hold = HOLD_FRAMES) {
  const unmatched = [...shown]
  const now = [...found]
    .sort((a, b) => b.confidence - a.confidence)
    .map((d) => {
      let best = -1
      let bestIou = MATCH_IOU
      unmatched.forEach((old, i) => {
        const overlap = old.label === d.label ? iou(old.box, d.box) : 0
        if (overlap >= bestIou) {
          best = i
          bestIou = overlap
        }
      })
      if (best < 0) return { ...d, missed: 0 }
      const [old] = unmatched.splice(best, 1)
      const box = {
        x: mix(old.box.x, d.box.x),
        y: mix(old.box.y, d.box.y),
        w: mix(old.box.w, d.box.w),
        h: mix(old.box.h, d.box.h),
      }
      return { ...d, box, missed: 0 }
    })
  const held = unmatched
    .filter((old) => (old.missed ?? 0) < hold)
    .map((old) => ({ ...old, missed: (old.missed ?? 0) + 1 }))
  return [...now, ...held]
}
