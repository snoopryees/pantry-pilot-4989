import { NavLink } from 'react-router'

// The two ways to add groceries. People do one or the other: a receipt already lists produce
// (PLU codes) and weighed meat, so loose items is for food bought without one.
const MODES = [
  { to: '/app/scan', label: 'Receipt', icon: 'receipt' },
  { to: '/app/scan/loose', label: 'Loose items', icon: 'camera' },
]

/** Pill switch between Scan receipt and Add loose items. Replaces the history entry, so Back
 * leaves the Scan screen instead of flipping between the two. */
export default function ScanModeSwitch() {
  return (
    <nav aria-label="What to scan" className="mb-4 flex rounded-full bg-neutral-bg p-1">
      {MODES.map((mode) => (
        <NavLink
          key={mode.to}
          to={mode.to}
          end
          replace
          className={({ isActive }) =>
            `flex flex-1 items-center justify-center gap-1.5 rounded-full px-3 py-2 text-sm font-semibold transition-colors ${
              isActive ? 'bg-surface text-ink shadow-sm' : 'text-ink-muted hover:text-ink'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <img
                src={`/icons/${mode.icon}.svg`}
                alt=""
                width={18}
                height={18}
                className={isActive ? undefined : 'opacity-60'}
              />
              {mode.label}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  )
}
