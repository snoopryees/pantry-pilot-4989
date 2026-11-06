import Chip from './Chip'

/** A pantry/receipt row: initial avatar, name, sub-line and an optional chip. */
export default function ItemRow({ name, note, chip, onClick }) {
  const Tag = onClick ? 'button' : 'div'
  return (
    <Tag
      onClick={onClick}
      className="flex w-full items-center gap-3 rounded-card border border-line bg-surface p-3 text-left"
    >
      <span
        aria-hidden
        className="grid size-10 shrink-0 place-items-center rounded-lg bg-neutral-bg font-semibold text-ink-muted"
      >
        {name.charAt(0).toUpperCase()}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-semibold">{name}</span>
        {note && <span className="block truncate text-sm text-ink-muted">{note}</span>}
      </span>
      {chip && <Chip variant={chip.variant}>{chip.label}</Chip>}
    </Tag>
  )
}
