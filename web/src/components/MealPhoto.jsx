import { useState } from 'react'
import { LogoMark } from './Brand'

/**
 * A meal's photo (TheMealDB's, for meals built from a recipe), or the Pantry Pilot mark on the
 * brand tint when there isn't one: meals the AI wrote have no photo, and a TheMealDB image that
 * fails to load (offline, or gone) falls back the same way. `className` sizes and rounds it.
 */
export default function MealPhoto({ src, className = '', logoWidth = 72 }) {
  const [failed, setFailed] = useState(false)
  if (src && !failed) {
    return (
      <img
        src={src}
        alt=""
        draggable={false}
        onError={() => setFailed(true)}
        className={`object-cover ${className}`}
      />
    )
  }
  return (
    <div
      aria-hidden
      data-testid="meal-photo-default"
      className={`flex items-center justify-center bg-primary-soft ${className}`}
    >
      <LogoMark width={logoWidth} className="opacity-80" />
    </div>
  )
}
