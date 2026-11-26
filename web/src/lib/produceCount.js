// Counting receipt produce from a photo. A receipt gives bananas as a weight (1.2 kg), but in the
// kitchen they're counted (6 bananas), so Review receipt offers one photo of the produce and the
// grocery detector (or Gemini, when it finds nothing) counts each food in it.
import { FOOD_LABELS } from '../data/haulFoods'

// Longest first, so "sweet potato" is matched before "potato" and "bell pepper" before "pepper".
const LABELS = [...FOOD_LABELS]
  .filter((label) => label !== 'meat_tray') // a tray is a weight, not a count
  .sort((a, b) => b.length - a.length)

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
// "banana" matches "Bananas", "tomato" "Tomatoes", "peach" "Peaches"; "apple" doesn't match
// "Pineapple" because the word must start there.
const PATTERNS = LABELS.map((label) => [
  label,
  new RegExp(`\\b${escape(label.replace(/_/g, ' '))}(e?s)?\\b`, 'i'),
])

/**
 * The detector label a receipt line can be counted as, or null. Only produce (PLU lines) is
 * counted: "Apple juice" has a barcode, so it never matches "apple".
 */
export function countLabel(line) {
  if (line.source !== 'plu' || line.removed) return null
  return PATTERNS.find(([, pattern]) => pattern.test(line.name))?.[0] ?? null
}

/** How many of each food the photo shows: Map(label -> count). */
export function countFoods(detections) {
  const counts = new Map()
  for (const { label } of detections) counts.set(label, (counts.get(label) ?? 0) + 1)
  return counts
}

/**
 * The changes to make to each countable line: { id: { quantity, unit: 'count' } } for the foods
 * the photo shows. When two lines are the same food, only the first takes the count, so it isn't
 * doubled; the other keeps its weight.
 */
export function countChanges(lines, counts) {
  const changes = {}
  const used = new Set()
  for (const line of lines) {
    const label = countLabel(line)
    if (!label || used.has(label) || !counts.get(label)) continue
    used.add(label)
    changes[line.id] = { quantity: counts.get(label), unit: 'count', counted: true }
  }
  return changes
}
