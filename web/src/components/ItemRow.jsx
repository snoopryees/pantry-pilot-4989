import Chip from './Chip'

/** Figma "Item Row": initial thumb, name, meta line and an optional chip. */
export default function ItemRow({ name, note, chip, onClick }) {
  const Tag = onClick ? 'button' : 'div'
  return (
    <Tag
      onClick={onClick}
      className="flex w-full items-center gap-3 rounded-row border border-line bg-surface px-3.5 py-3 text-left"
    >
      <span
        aria-hidden
        className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-neutral-bg text-base font-semibold text-ink-muted"
      >
        {name.charAt(0).toUpperCase()}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-[15px] font-semibold">{name}</span>
        {note && <span className="truncate text-[13px] text-ink-muted">{note}</span>}
      </span>
      {chip && <Chip variant={chip.variant}>{chip.label}</Chip>}
    </Tag>
  )
}
