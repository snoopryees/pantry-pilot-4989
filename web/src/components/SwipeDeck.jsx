import { useLayoutEffect, useRef, useState } from 'react'
import Chip from './Chip'

const SWIPE_AT = 100 // px of drag that counts as a decision
const TAP_WITHIN = 6 // px: a press that moves less than this is a tap, which opens the details
const EXIT_MS = 220

/**
 * Tinder-style deck: swipe a card right (or tap ✓, or press →) to accept it, left (✕, ←) to skip.
 * Tapping the card (or the ⓘ button) calls onOpen(meal) to show its details; `paused` stops the
 * arrow keys while those are open. Calls onDone(accepted) once every card has been decided.
 *
 * Skipping a meal that has `alternatives` (other recipes for the same slot) puts the first one
 * in its place, so the slot isn't left empty; the rest come up if that one is skipped too.
 */
export default function SwipeDeck({ meals, onDone, onOpen, paused = false }) {
  const [deck, setDeck] = useState(meals)
  const [shownMeals, setShownMeals] = useState(meals)
  const [index, setIndex] = useState(0)
  const [accepted, setAccepted] = useState([])
  const [dx, setDx] = useState(0)
  const [leaving, setLeaving] = useState(null) // 'left' | 'right' while a card flies off
  const [dragging, setDragging] = useState(false)
  const startX = useRef(0)

  // New suggestions start a new deck.
  if (meals !== shownMeals) {
    setShownMeals(meals)
    setDeck(meals)
    setIndex(0)
    setAccepted([])
  }

  const meal = deck[index]
  const next = deck[index + 1]

  function decide(direction) {
    if (!meal || leaving) return
    setLeaving(direction)
    setTimeout(() => {
      setLeaving(null)
      setDx(0)
      const [alternative, ...others] = meal.alternatives ?? []
      if (direction === 'left' && alternative) {
        const swap = { ...alternative, alternatives: others, alternativeFor: meal.title }
        setDeck([...deck.slice(0, index), swap, ...deck.slice(index + 1)])
        return
      }
      const nowAccepted = direction === 'right' ? [...accepted, meal] : accepted
      setAccepted(nowAccepted)
      if (index + 1 >= deck.length) onDone(nowAccepted)
      else setIndex(index + 1)
    }, EXIT_MS)
  }

  // Arrow keys work too, so the deck isn't touch-only. A layout effect, so the listener with the
  // current card is in place by the time that card is on screen: with useEffect, a key pressed
  // just after a card appeared could reach the previous listener, which saw a card still leaving
  // and dropped the key.
  useLayoutEffect(() => {
    const onKey = (e) => {
      if (paused) return
      if (e.key === 'ArrowRight') decide('right')
      if (e.key === 'ArrowLeft') decide('left')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  function onPointerDown(e) {
    if (leaving) return
    startX.current = e.clientX
    setDragging(true)
    e.currentTarget.setPointerCapture?.(e.pointerId)
  }
  function onPointerMove(e) {
    if (dragging) setDx(e.clientX - startX.current)
  }
  function onPointerUp() {
    if (!dragging) return
    setDragging(false)
    if (Math.abs(dx) < TAP_WITHIN) {
      setDx(0)
      onOpen?.(meal)
    } else if (dx > SWIPE_AT) decide('right')
    else if (dx < -SWIPE_AT) decide('left')
    else setDx(0)
  }

  if (!meal) return null

  const offset = leaving === 'right' ? 600 : leaving === 'left' ? -600 : dx
  const lean = Math.max(-1, Math.min(1, offset / SWIPE_AT))

  return (
    <div className="flex flex-col items-center gap-5">
      <p className="text-sm text-ink-muted" aria-live="polite">
        {index + 1} of {deck.length}
      </p>

      <div className="relative h-107.5 w-full">
        {next && (
          <div aria-hidden className="absolute inset-0 scale-95 opacity-70">
            <MealCard meal={next} />
          </div>
        )}
        {/* key: each meal gets its own element, so the next card appears in place instead of the
            flown-off one sliding back with the next meal on it. */}
        <div
          key={meal.id}
          data-testid="swipe-card"
          className="absolute inset-0 touch-none select-none"
          style={{
            transform: `translateX(${offset}px) rotate(${offset / 18}deg)`,
            transition: dragging ? 'none' : `transform ${EXIT_MS}ms ease-out`,
          }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          <MealCard meal={meal} hint={Boolean(onOpen)} />
          <Stamp show={lean > 0} opacity={lean} className="left-4 border-fresh-fg text-fresh-fg">
            Add
          </Stamp>
          <Stamp
            show={lean < 0}
            opacity={-lean}
            className="right-4 border-urgent-fg text-urgent-fg"
          >
            Skip
          </Stamp>
        </div>
      </div>

      <div className="flex items-center gap-8">
        <RoundButton label={`Skip ${meal.title}`} onClick={() => decide('left')} tone="skip">
          ✕
        </RoundButton>
        {onOpen && (
          <RoundButton label={`Recipe for ${meal.title}`} onClick={() => onOpen(meal)} small>
            i
          </RoundButton>
        )}
        <RoundButton label={`Add ${meal.title}`} onClick={() => decide('right')} tone="add">
          ✓
        </RoundButton>
      </div>
      <p className="text-xs text-ink-muted">Swipe right to add, left to skip</p>
    </div>
  )
}

function MealCard({ meal, hint }) {
  return (
    <article className="flex h-full flex-col overflow-hidden rounded-card border border-line bg-surface shadow-lg">
      {meal.image ? (
        <img
          src={meal.image}
          alt=""
          draggable={false}
          className="h-44 w-full shrink-0 object-cover"
        />
      ) : (
        <div aria-hidden className="h-44 w-full shrink-0 bg-primary-soft" />
      )}
      <div className="flex min-h-0 flex-1 flex-col gap-2 p-4">
        <p className="text-xs text-ink-muted">{meal.when}</p>
        {meal.alternativeFor && (
          <p className="text-xs font-medium text-primary">Instead of {meal.alternativeFor}</p>
        )}
        <h2 className="text-xl leading-tight font-semibold">{meal.title}</h2>
        {meal.uses?.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {meal.uses.map((u) => (
              <Chip key={u.label} variant={u.variant}>
                {u.label}
              </Chip>
            ))}
          </div>
        )}
        {meal.ingredients?.length > 0 && (
          <p className="line-clamp-3 text-sm text-ink-muted">
            You&apos;ll need: {meal.ingredients.join(', ')}
          </p>
        )}
        {hint && (
          <p className="mt-auto text-xs font-medium text-primary">
            Tap for the recipe and shopping list
          </p>
        )}
      </div>
    </article>
  )
}

function Stamp({ show, opacity, className, children }) {
  if (!show) return null
  return (
    <span
      aria-hidden
      style={{ opacity }}
      className={`absolute top-4 rounded-lg border-2 bg-surface/80 px-3 py-1 text-lg font-bold uppercase ${className}`}
    >
      {children}
    </span>
  )
}

function RoundButton({ label, onClick, tone, small = false, children }) {
  const colours =
    {
      add: 'border-fresh-fg text-fresh-fg hover:bg-fresh-bg',
      skip: 'border-urgent-fg text-urgent-fg hover:bg-urgent-bg',
    }[tone] ?? 'border-line font-serif text-ink-muted italic hover:bg-canvas'
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className={`flex ${small ? 'size-12 text-xl' : 'size-16 text-2xl'} items-center justify-center rounded-full border-2 bg-surface font-bold shadow-sm transition-colors ${colours}`}
    >
      {children}
    </button>
  )
}
