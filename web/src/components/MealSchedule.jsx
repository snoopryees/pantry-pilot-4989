import { useEffect, useState } from 'react'
import { api, AuthError } from '../api/client'
import { WEEKDAYS } from '../lib/shopping'

// Same order as MEAL_SLOTS in api/app/models.py.
const MEALS = [
  ['breakfast', 'Breakfast'],
  ['lunch', 'Lunch'],
  ['dinner', 'Dinner'],
]

const toggle = (meals, meal) =>
  meals.includes(meal)
    ? meals.filter((m) => m !== meal)
    : MEALS.map(([m]) => m).filter((m) => m === meal || meals.includes(m))

/**
 * Which meals to plan on each day of the week, as a grid of checkboxes (Monday first, like the
 * API). Loads and saves /me/meal-schedule itself; `onSaved` runs after each successful save,
 * because the meal plan depends on it. The last ticked meal can't be unticked: a plan needs one.
 */
export default function MealSchedule({ onSaved }) {
  const [days, setDays] = useState(null)
  const [saveFailed, setSaveFailed] = useState(false)

  useEffect(() => {
    let current = true
    // Only a login error gets to the catch; the app is already on its way to the login screen.
    api
      .getMealSchedule()
      .then((schedule) => current && setDays(schedule.days))
      .catch(() => {})
    return () => {
      current = false
    }
  }, [])

  // Shows the change at once, then saves it. A failed save puts it back.
  async function change(weekday, meal) {
    const previous = days
    const next = days.map((meals, i) => (i === weekday ? toggle(meals, meal) : meals))
    setDays(next)
    setSaveFailed(false)
    try {
      setDays((await api.saveMealSchedule(next)).days)
      onSaved?.()
    } catch (err) {
      if (err instanceof AuthError) return
      setDays(previous)
      setSaveFailed(true)
    }
  }

  const total = days?.reduce((sum, meals) => sum + meals.length, 0) ?? 0
  return (
    <div className="rounded-card border border-line bg-surface p-4">
      <table className="w-full text-sm">
        <caption className="sr-only">Meals to plan each day</caption>
        <thead>
          <tr className="text-xs text-ink-muted">
            <th scope="col" className="pb-2 text-left font-medium">
              <span className="sr-only">Day</span>
            </th>
            {MEALS.map(([meal, label]) => (
              <th key={meal} scope="col" className="pb-2 font-medium">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {WEEKDAYS.map((day, weekday) => (
            <tr key={day} className="border-t border-line">
              <th scope="row" className="py-2 text-left font-medium">
                {day}
              </th>
              {MEALS.map(([meal, label]) => {
                const checked = days?.[weekday].includes(meal) ?? false
                return (
                  <td key={meal} className="py-2 text-center">
                    <input
                      type="checkbox"
                      aria-label={`${day} ${label.toLowerCase()}`}
                      disabled={!days || (checked && total === 1)}
                      checked={checked}
                      onChange={() => change(weekday, meal)}
                      className="size-5 accent-primary"
                    />
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {saveFailed && (
        <p role="alert" className="mt-2 text-sm text-urgent-fg">
          That didn&apos;t save. Check your connection and try again.
        </p>
      )}
    </div>
  )
}
