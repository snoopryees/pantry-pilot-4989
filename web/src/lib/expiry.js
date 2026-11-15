const DAY_MS = 24 * 60 * 60 * 1000

function startOfDay(date) {
  const d = new Date(date)
  d.setHours(0, 0, 0, 0)
  return d
}

/** Whole days from `from` (default today) until `date`. Negative means past. */
export function daysUntil(date, from = new Date()) {
  return Math.round((startOfDay(date) - startOfDay(from)) / DAY_MS)
}

/** Date `n` days from today (handy for mock data). */
export function addDays(n, from = new Date()) {
  return new Date(startOfDay(from).getTime() + n * DAY_MS)
}

/** Which Chip variant to show for an item with `days` left. */
export function expiryVariant(days) {
  if (days == null) return 'neutral'
  if (days <= 2) return 'urgent'
  if (days <= 4) return 'soon'
  return 'fresh'
}

export function expiryLabel(days) {
  if (days == null) return 'Check'
  if (days < 0) return 'Past date'
  if (days === 0) return 'Today'
  if (days === 1) return '1 day'
  return `${days} days`
}

const shortDate = new Intl.DateTimeFormat('en-CA', { month: 'short', day: 'numeric' })
const shortDateWithYear = new Intl.DateTimeFormat('en-CA', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
})
const longDate = new Intl.DateTimeFormat('en-CA', {
  weekday: 'long',
  month: 'short',
  day: 'numeric',
})

/** "Nov 13", or "Nov 13, 2027" outside this year, so a date a year away doesn't look like today. */
export function formatShortDate(date, today = new Date()) {
  const d = new Date(date)
  return (d.getFullYear() === today.getFullYear() ? shortDate : shortDateWithYear).format(d)
}
export const formatLongDate = (date) => longDate.format(new Date(date))
