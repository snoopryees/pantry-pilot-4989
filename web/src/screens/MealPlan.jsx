import { Outlet } from 'react-router'
import Button from '../components/Button'
import Chip from '../components/Chip'
import { PageHeader, Screen } from '../components/Screen'
import { mealPlan } from '../data/mock'

// 06 Meal plan. Child route /meals/check-in renders the check-in sheet on top (07).
export default function MealPlan() {
  return (
    <Screen withTabBar>
      <PageHeader title="This week" subtitle={mealPlan.summary} />

      <ul className="flex flex-col gap-3">
        {mealPlan.meals.map((meal) => (
          <li key={meal.id} className="rounded-card border border-line bg-surface p-4">
            <div className="flex items-center justify-between text-xs text-ink-muted">
              <span>{meal.when}</span>
              <button type="button" className="text-sm font-medium text-primary">
                Swap
              </button>
            </div>
            <h2 className="mt-1.5 text-lg font-semibold">{meal.title}</h2>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {meal.uses.map((u) => (
                <Chip key={u.label} variant={u.variant}>
                  {u.label}
                </Chip>
              ))}
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-ink-muted">+ {mealPlan.moreDays} more days</p>

      <section className="mt-4 rounded-card bg-primary-soft p-4">
        <p className="font-semibold">
          Only {mealPlan.extras.length} extras to buy: {mealPlan.extras.join(', ')}
        </p>
        <p className="mt-1.5 text-sm text-ink-muted">{mealPlan.critic}</p>
      </section>

      <Button to="/app/meals/check-in" variant="secondary" className="mt-6">
        Log what you used
      </Button>

      <Outlet />
    </Screen>
  )
}
