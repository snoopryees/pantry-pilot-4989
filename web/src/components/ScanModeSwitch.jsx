import { NavLink } from 'react-router'

/** Bars of a barcode, drawn in the Figma icons' style (there's no barcode icon in the export). */
function BarcodeIcon({ className }) {
  return (
    <svg
      width={18}
      height={18}
      viewBox="0 0 22 22"
      fill="none"
      aria-hidden="true"
      className={`text-primary ${className ?? ''}`}
    >
      <path
        d="M3.5 6.5V4.5H6M16 4.5H18.5V6.5M18.5 15.5V17.5H16M6 17.5H3.5V15.5M7 8V14M9.5 8V14M12 8V14M15 8V14"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

// The ways to add groceries. Receipt and loose items are either/or: a receipt already lists
// produce (PLU codes) and weighed meat, so loose items is for food bought without one. Barcode
// adds one packaged item at a time (a gift, a corner-store snack, a receipt that didn't scan).
const MODES = [
  { to: '/app/scan', label: 'Receipt', icon: 'receipt' },
  { to: '/app/scan/loose', label: 'Loose items', icon: 'camera' },
  { to: '/app/scan/barcode', label: 'Barcode', Icon: BarcodeIcon },
]

/** Pill switch between Scan receipt, Add loose items and Add by barcode. Replaces the history
 * entry, so Back leaves the Scan screen instead of flipping between them. */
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
            `flex flex-1 items-center justify-center gap-1 rounded-full px-2 py-2 text-sm font-semibold whitespace-nowrap transition-colors ${
              isActive ? 'bg-surface text-ink shadow-sm' : 'text-ink-muted hover:text-ink'
            }`
          }
        >
          {({ isActive }) => (
            <>
              {mode.Icon ? (
                <mode.Icon className={isActive ? undefined : 'opacity-60'} />
              ) : (
                <img
                  src={`/icons/${mode.icon}.svg`}
                  alt=""
                  width={18}
                  height={18}
                  className={isActive ? undefined : 'opacity-60'}
                />
              )}
              {mode.label}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  )
}
