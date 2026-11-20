import { useEffect } from 'react'

/** Modal bottom sheet with a dimmed backdrop. Closes on backdrop tap or Escape. */
export default function BottomSheet({ open, onClose, labelledBy, children }) {
  useEffect(() => {
    if (!open) return
    const onKey = (e) => e.key === 'Escape' && onClose?.()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  return (
    // Above the "receipt ready" banner (z-30), which otherwise sat on the sheet's Save button.
    <div className="fixed inset-0 z-40 flex items-end justify-center">
      <button
        type="button"
        aria-label="Close"
        className="absolute inset-0 bg-black/40"
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className="relative w-full max-w-md rounded-t-3xl bg-surface px-6 pt-3 pb-[max(env(safe-area-inset-bottom),24px)]"
      >
        <div aria-hidden className="mb-4 h-1.5 w-10 rounded-full bg-line" />
        {children}
      </div>
    </div>
  )
}
