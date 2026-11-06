const variants = {
  urgent: 'bg-urgent-bg text-urgent-fg',
  soon: 'bg-soon-bg text-soon-fg',
  fresh: 'bg-fresh-bg text-fresh-fg',
  neutral: 'bg-neutral-bg text-neutral-fg',
}

/** Expiry chip (Figma Chip/*): urgent (≤2 days), soon (≤4 days), fresh, or neutral. */
export default function Chip({ variant = 'neutral', children }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full px-2 py-1 text-xs leading-none font-medium whitespace-nowrap ${variants[variant]}`}
    >
      {children}
    </span>
  )
}
