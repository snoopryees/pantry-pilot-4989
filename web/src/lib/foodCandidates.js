// The foods to offer when the user fixes a box's name on Add loose items: the model's own
// runner-up guesses first, then foods that look like the one it named, then the rest A to Z.
import { FOOD_LABELS } from '../data/haulFoods'

/** "bell_pepper" -> "Bell pepper". */
export function foodName(label) {
  const words = label.replaceAll('_', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

// Foods a detector (or a person at a glance) mixes up. A food can be in more than one group.
const LOOKALIKES = [
  ['orange', 'lemon', 'lime', 'grapefruit', 'mango', 'peach', 'nectarine'],
  ['apple', 'pear', 'peach', 'nectarine', 'plum', 'pomegranate', 'tomato', 'onion'],
  ['tomato', 'bell_pepper', 'chili_pepper', 'strawberry', 'radish'],
  ['cucumber', 'zucchini', 'eggplant', 'okra', 'leek'],
  ['lettuce', 'cabbage', 'spinach', 'leek'],
  ['broccoli', 'cauliflower', 'cabbage'],
  ['potato', 'sweet_potato', 'onion', 'turnip', 'beet', 'ginger', 'garlic', 'radish', 'mushroom'],
  ['watermelon', 'melon', 'pumpkin', 'papaya', 'pineapple'],
  ['carrot', 'sweet_potato', 'chili_pepper', 'radish'],
  ['banana', 'corn', 'mango', 'papaya'],
  ['grape', 'plum', 'pea', 'passion_fruit'],
  ['kiwi', 'potato', 'passion_fruit', 'avocado'],
  ['avocado', 'mango', 'eggplant'],
]

const MAX_LIKELY = 6

/**
 * @param {string | null} label what the box is called now (null for a box the user just drew)
 * @param {string[]} alternatives other names the model gave the box, most likely first
 * @returns {{ likely: string[], rest: string[] }} food labels: `likely` to show first, `rest`
 *   A to Z by name. Neither includes `label`.
 */
export function candidates(label, alternatives = []) {
  const looksLike = label ? LOOKALIKES.filter((group) => group.includes(label)).flat() : []
  const likely = [...new Set([...alternatives, ...looksLike])]
    .filter((food) => food !== label && FOOD_LABELS.has(food))
    .slice(0, MAX_LIKELY)
  const rest = [...FOOD_LABELS]
    .filter((food) => food !== label && !likely.includes(food))
    .sort((a, b) => foodName(a).localeCompare(foodName(b)))
  return { likely, rest }
}
