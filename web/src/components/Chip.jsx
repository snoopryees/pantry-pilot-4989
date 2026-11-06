const variants = {
  urgent: 'bg-urgent-bg text-urgent-fg',
  soon: 'bg-soon-bg text-soon-fg',
  fresh: 'bg-fresh-bg text-fresh-fg',
  neutral: 'bg-neutral-bg text-neutral-fg',
}

/** Expiry chip: urgent (≤2 days), soon (≤4 days), fresh, or neutral. */
export default function Chip({ variant = 'neutral', children }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-md px-2 py-0.5 text-sm font-medium whitespace-nowrap ${variants[variant]}`}
    >
      {children}
    </span>
  )
}
