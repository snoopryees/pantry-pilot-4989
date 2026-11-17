// Amounts on pantry items: a quantity in "g", "ml" or "count" (same as Unit in api/app/models.py).

export const UNITS = [
  { value: 'g', label: 'grams (g)', step: 100 },
  { value: 'ml', label: 'millilitres (mL)', step: 250 },
  { value: 'count', label: 'count', step: 1 },
]

/** How much a quick Use / Add changes by, by default. */
export const stepFor = (unit) => UNITS.find((u) => u.value === unit)?.step ?? 1

/** Up to 2 decimals, without trailing zeros: 1.5, 2, 0.25. */
const tidy = (n) => String(Math.round(n * 100) / 100)

/** "500 g", "1.5 kg", "250 mL", "2 L", "6", or null when the amount isn't tracked. */
export function formatAmount(quantity, unit) {
  if (quantity == null || !unit) return null
  if (unit === 'g') return quantity >= 1000 ? `${tidy(quantity / 1000)} kg` : `${tidy(quantity)} g`
  if (unit === 'ml') return quantity >= 1000 ? `${tidy(quantity / 1000)} L` : `${tidy(quantity)} mL`
  return tidy(quantity)
}

/** The item row's second line: "500 g left · bought Oct 21". */
export function itemNote(item) {
  const amount = formatAmount(item.quantity, item.unit)
  return [amount && `${amount} left`, item.note].filter(Boolean).join(' · ')
}
