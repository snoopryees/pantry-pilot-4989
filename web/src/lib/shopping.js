import { formatLongDate } from './expiry'

// Python's date.weekday() order, which the API uses: 0 is Monday.
export const WEEKDAYS = [
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
  'Sunday',
]

// shoppingEveryWeeks options. 4 weeks stands in for "once a month".
export const HOW_OFTEN = [
  [1, 'Every week'],
  [2, 'Every 2 weeks'],
  [3, 'Every 3 weeks'],
  [4, 'Every 4 weeks (monthly)'],
]

/** "Next trip: Wed, Nov 18" and why, from GET /me/shopping. */
export function tripSummary(shopping) {
  if (!shopping) return 'Loading your shopping trip…'
  const { tripStatus, nextTrip, shoppingWeekday } = shopping
  if (tripStatus === 'overdue') {
    return `You were due to shop on ${WEEKDAYS[shoppingWeekday]}. Planning as if you'll go tomorrow.`
  }
  if (!nextTrip) return 'Pick the day you usually shop, or a date for your next trip.'
  const when = formatLongDate(nextTrip)
  if (tripStatus === 'override' && shoppingWeekday != null) {
    return `Next trip: ${when}, instead of your usual ${WEEKDAYS[shoppingWeekday]}.`
  }
  return `Next trip: ${when}.`
}
