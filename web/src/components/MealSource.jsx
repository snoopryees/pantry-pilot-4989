/**
 * Where a meal came from: a TheMealDB recipe (it has a `recipeId`) or a suggestion the AI wrote
 * itself. Shown on the swipe card, the plan card and the recipe page, so it's always clear
 * which meals are real recipes and which are the AI's own.
 */
export default function MealSource({ meal, className = '' }) {
  const fromRecipe = Boolean(meal.recipeId)
  return (
    <span
      className={`inline-flex w-fit items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${
        fromRecipe ? 'bg-primary-soft text-primary' : 'bg-neutral-bg text-neutral-fg'
      } ${className}`}
    >
      {fromRecipe ? 'TheMealDB recipe' : 'AI suggestion'}
    </span>
  )
}
