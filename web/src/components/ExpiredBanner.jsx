import { Link, useLocation } from 'react-router'
import { CHECK_PARAM, CHECK_VALUE } from '../lib/expiredCheck'
import { expiredItems, usePantry } from '../lib/usePantry'

/**
 * "2 items are past best-before · Check them", shown while any are. Opens the past best-before
 * prompt again (after Later) by adding ?check=expired to the current screen's URL.
 */
export default function ExpiredBanner() {
  const [pantry] = usePantry()
  const { pathname } = useLocation()
  const count = pantry ? expiredItems(pantry).length : 0
  if (count === 0) return null
  return (
    <section
      aria-label="Past best-before"
      className="mb-4 flex items-center justify-between gap-3 rounded-card bg-urgent-bg px-4 py-3"
    >
      <p className="text-sm font-medium text-urgent-fg">
        {count === 1 ? '1 item is' : `${count} items are`} past best-before
      </p>
      <Link
        to={`${pathname}?${CHECK_PARAM}=${CHECK_VALUE}`}
        className="shrink-0 text-sm font-semibold text-urgent-fg underline"
      >
        Check them
      </Link>
    </section>
  )
}
