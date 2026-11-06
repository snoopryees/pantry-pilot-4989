import { Link, useNavigate } from 'react-router'

/** Page shell: safe-area top padding, 20px gutters, and room for the tab bar when shown. */
export function Screen({ children, withTabBar = false, className = '' }) {
  return (
    <main
      className={`mx-auto flex min-h-dvh max-w-md flex-col px-5 pt-safe ${
        withTabBar ? 'pb-[calc(var(--spacing-tabbar)+env(safe-area-inset-bottom)+24px)]' : 'pb-8'
      } ${className}`}
    >
      {children}
    </main>
  )
}

/** "‹ Back" link. Without `to`, it goes back in history. */
export function BackLink({ to, children = '‹ Back' }) {
  const navigate = useNavigate()
  const className = 'mb-3 self-start text-sm font-medium text-primary'
  if (to) {
    return (
      <Link to={to} className={className}>
        {children}
      </Link>
    )
  }
  return (
    <button type="button" className={className} onClick={() => navigate(-1)}>
      {children}
    </button>
  )
}

export function PageHeader({ title, subtitle }) {
  return (
    <header className="mb-4">
      <h1 className="text-[28px] leading-tight font-bold">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-ink-muted">{subtitle}</p>}
    </header>
  )
}

export function SectionTitle({ children, action }) {
  return (
    <div className="mt-6 mb-3 flex items-baseline justify-between">
      <h2 className="font-semibold">{children}</h2>
      {action}
    </div>
  )
}
