import { useEffect } from 'react'
import Button from './Button'
import Chip from './Chip'
import MealPhoto from './MealPhoto'
import { recipeSearchUrl } from '../lib/recipeSearch'
import MealSource from './MealSource'

/**
 * Full-screen recipe page for one meal: photo on top, quick facts, the ingredients (each marked
 * "In pantry" or "To buy", with the recipe's measure), then the steps and a link to the full
 * recipe. Plans saved before have/need existed still list their ingredients, just without the
 * marks. With `onCook` (a meal in the plan), Done calls onCook(meal) so the
 * finished-cooking check can run; otherwise it just closes.
 */
export default function MealDetails({ meal, onClose, onCook }) {
  useEffect(() => {
    if (!meal) return undefined
    const onKey = (e) => e.key === 'Escape' && onClose?.()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [meal, onClose])

  if (!meal) return null

  const have = new Set(meal.have ?? [])
  const need = new Set(meal.need ?? [])
  const marked = have.size > 0 || need.size > 0
  const ingredients = meal.ingredients?.length ? meal.ingredients : [...have, ...need]
  const steps = meal.steps ?? []
  const measures = new Map((meal.amounts ?? []).map((a) => [a.name.toLowerCase(), a.text]))

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="meal-details-title"
      className="fixed inset-0 z-40 flex justify-center bg-black/40"
    >
      <div className="flex h-full w-full max-w-md flex-col bg-canvas">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="relative h-[38dvh] min-h-56 w-full shrink-0 bg-primary-soft">
            <MealPhoto src={meal.image} className="h-full w-full" logoWidth={120} />
            <button
              type="button"
              aria-label="Back"
              onClick={onClose}
              className="absolute top-[max(env(safe-area-inset-top),16px)] left-4 flex size-10 items-center justify-center rounded-xl bg-surface/90 text-xl text-ink shadow-sm"
            >
              ‹
            </button>
          </div>

          <div className="px-5 pt-5 pb-6">
            <p className="text-xs text-ink-muted">{meal.when}</p>
            <MealSource meal={meal} className="mt-1.5" />
            <h2 id="meal-details-title" className="mt-1 text-2xl leading-tight font-semibold">
              {meal.title}
            </h2>

            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-sm text-ink-muted">
              {marked && (
                <>
                  <Fact icon={<CheckIcon />}>{have.size} in pantry</Fact>
                  <Fact icon={<BagIcon />}>{need.size} to buy</Fact>
                </>
              )}
              {steps.length > 0 && (
                <Fact icon={<ListIcon />}>
                  {steps.length} step{steps.length === 1 ? '' : 's'}
                </Fact>
              )}
            </div>

            {meal.uses?.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {meal.uses.map((u) => (
                  <Chip key={u.label} variant={u.variant}>
                    {u.label}
                  </Chip>
                ))}
              </div>
            )}

            <h3 className="mt-6 mb-1 text-base font-semibold">Ingredients</h3>
            {ingredients.length ? (
              <ul aria-label="Ingredients" className="divide-y divide-line">
                {ingredients.map((item) => (
                  <IngredientRow
                    key={item}
                    name={item}
                    measure={measures.get(item.toLowerCase())}
                    status={!marked ? null : have.has(item) ? 'have' : 'need'}
                  />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-ink-muted">Get new suggestions to see what this needs.</p>
            )}

            <h3 className="mt-6 mb-2 text-base font-semibold">How to make it</h3>
            {steps.length ? (
              <ol
                aria-label="Steps"
                className="flex list-decimal flex-col gap-2 pl-5 text-sm leading-relaxed"
              >
                {steps.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-ink-muted">No steps for this one yet.</p>
            )}
            {meal.recipeUrl ? (
              <a
                href={meal.recipeUrl}
                target="_blank"
                rel="noreferrer"
                className="mt-3 inline-block text-sm font-medium text-primary"
              >
                Full recipe on TheMealDB ↗
              </a>
            ) : (
              <a
                href={recipeSearchUrl(meal.title)}
                target="_blank"
                rel="noreferrer"
                className="mt-3 inline-block text-sm font-medium text-primary"
              >
                Search the web for a recipe like this ↗
              </a>
            )}
          </div>
        </div>

        <div className="shrink-0 border-t border-line bg-canvas px-5 pt-3 pb-[max(env(safe-area-inset-bottom),16px)]">
          <Button onClick={onCook ? () => onCook(meal) : onClose}>Done</Button>
        </div>
      </div>
    </div>
  )
}

function IngredientRow({ name, measure, status }) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      <span
        aria-hidden
        className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-surface text-sm font-semibold text-ink-muted uppercase shadow-sm"
      >
        {name.trim().charAt(0)}
      </span>
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-[15px] first-letter:uppercase">{name}</span>
        {measure && <span className="text-xs text-ink-muted">{measure}</span>}
      </span>
      {status === 'have' && <span className="text-sm text-fresh-fg">In pantry</span>}
      {status === 'need' && <span className="text-sm font-medium text-soon-fg">To buy</span>}
    </li>
  )
}

function Fact({ icon, children }) {
  return (
    <span className="flex items-center gap-1.5">
      {icon}
      {children}
    </span>
  )
}

const iconProps = {
  'aria-hidden': true,
  width: 16,
  height: 16,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
}

function CheckIcon() {
  return (
    <svg {...iconProps}>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 12.5l2.5 2.5L16 9.5" />
    </svg>
  )
}

function BagIcon() {
  return (
    <svg {...iconProps}>
      <path d="M6 8h12l-1 12H7L6 8z" />
      <path d="M9 8V6a3 3 0 0 1 6 0v2" />
    </svg>
  )
}

function ListIcon() {
  return (
    <svg {...iconProps}>
      <path d="M9 6h11M9 12h11M9 18h11" />
      <path d="M4 6h.01M4 12h.01M4 18h.01" />
    </svg>
  )
}
