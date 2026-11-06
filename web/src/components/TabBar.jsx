import { NavLink } from 'react-router'

const icon = 'size-6'
const stroke = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
}

const HomeIcon = () => (
  <svg viewBox="0 0 24 24" className={icon} {...stroke}>
    <path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z" />
  </svg>
)
const PantryIcon = () => (
  <svg viewBox="0 0 24 24" className={icon} {...stroke}>
    <rect x="4" y="3" width="16" height="18" rx="2" />
    <path d="M4 9h16M8 6h2M8 13v3" />
  </svg>
)
const ScanIcon = () => (
  <svg viewBox="0 0 24 24" className={icon} {...stroke}>
    <path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M7 12h10" />
  </svg>
)
const MealsIcon = () => (
  <svg viewBox="0 0 24 24" className={icon} {...stroke}>
    <rect x="3" y="5" width="18" height="16" rx="2" />
    <path d="M3 10h18M8 3v4M16 3v4" />
  </svg>
)

const tabs = [
  { to: '/', label: 'Home', Icon: HomeIcon, end: true },
  { to: '/pantry', label: 'Pantry', Icon: PantryIcon },
  { to: '/scan', label: 'Scan', Icon: ScanIcon },
  { to: '/meals', label: 'Meals', Icon: MealsIcon },
]

export default function TabBar() {
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface pb-safe"
    >
      <ul className="mx-auto flex h-tabbar max-w-md">
        {tabs.map(({ to, label, Icon, end }) => (
          <li key={to} className="flex-1">
            <NavLink
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex h-full flex-col items-center justify-center gap-1 text-xs font-medium ${
                  isActive ? 'text-primary' : 'text-ink-muted'
                }`
              }
            >
              <Icon />
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
