const base =
  'inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-sm font-medium transition-colors'
export const chipOn = `${base} border-primary bg-primary-soft text-primary`
const chipOff = `${base} border-line bg-surface text-ink hover:bg-canvas`

/** A pill that toggles on and off, for picking options (allergies, diets, cuisines). */
export default function ToggleChip({ pressed, children, ...props }) {
  return (
    <button type="button" aria-pressed={pressed} className={pressed ? chipOn : chipOff} {...props}>
      {pressed && <span aria-hidden="true">✓</span>}
      {children}
    </button>
  )
}
