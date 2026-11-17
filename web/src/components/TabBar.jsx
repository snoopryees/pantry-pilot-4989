import { NavLink } from 'react-router'

// Icons are the Figma tab icons (public/icons/tab-*.svg); active variants are the green versions.
// tab-profile was drawn to match them (the Figma file has no profile icon yet).
const tabs = [
  {
    key: 'home',
    to: '/app',
    end: true,
    label: 'Home',
    icon: 'tab-home',
    activeIcon: 'tab-home-active',
  },
  {
    key: 'pantry',
    to: '/app/pantry',
    label: 'Pantry',
    icon: 'tab-pantry',
    activeIcon: 'tab-pantry-active',
  },
  { key: 'scan', to: '/app/scan', label: 'Scan', icon: 'tab-scan', activeIcon: 'tab-scan' },
  {
    key: 'meals',
    to: '/app/meals',
    label: 'Meals',
    icon: 'tab-meals',
    activeIcon: 'tab-meals-active',
  },
  {
    key: 'profile',
    to: '/app/profile',
    label: 'Profile',
    icon: 'tab-profile',
    activeIcon: 'tab-profile-active',
  },
]

/**
 * Figma "Tab Bar". `active` forces a tab to look selected (used by the landing-page phone mockups,
 * where the router location is the landing page rather than the screen being shown).
 */
export default function TabBar({ active }) {
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-20 mx-auto min-h-tabbar max-w-md border-t border-line bg-surface px-5 pt-2.5 pb-[max(24px,env(safe-area-inset-bottom))]"
    >
      <ul className="flex items-start justify-between">
        {tabs.map((tab) => (
          <li key={tab.key}>
            <NavLink
              to={tab.to}
              end={tab.end}
              className="flex min-w-12 flex-col items-center gap-1 text-[11px]"
            >
              {({ isActive }) => {
                const on = active ? active === tab.key : isActive
                return (
                  <>
                    <img
                      src={`/icons/${on ? tab.activeIcon : tab.icon}.svg`}
                      alt=""
                      width={24}
                      height={24}
                    />
                    <span
                      className={on ? 'font-semibold text-primary' : 'font-medium text-ink-muted'}
                    >
                      {tab.label}
                    </span>
                  </>
                )
              }}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
