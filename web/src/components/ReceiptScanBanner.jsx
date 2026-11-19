import { useNavigate } from 'react-router'
import { resolveScan, useReceiptScan } from '../lib/receiptScan'

function summary(receipt) {
  const items = receipt.needsReview.length + receipt.matched.length
  const toCheck = receipt.needsReview.length
  const text = `${items} item${items === 1 ? '' : 's'}`
  return toCheck ? `${text}, ${toCheck} to check` : text
}

/**
 * Floats above the tab bar on every tab screen while a receipt is read in the background, so the
 * app stays usable meanwhile: "Reading your receipt…", then "Receipt ready" with Review, or
 * "Couldn't read your receipt" with Try again.
 */
export default function ReceiptScanBanner() {
  const scan = useReceiptScan()
  const navigate = useNavigate()
  if (!scan) return null

  const ready = scan.status === 'ready' && scan.receipt
  const failed = scan.status === 'failed'
  const title = ready
    ? `${scan.receipt.store ? `${scan.receipt.store} receipt` : 'Receipt'} ready`
    : failed
      ? "Couldn't read your receipt"
      : 'Reading your receipt…'
  const detail = ready
    ? summary(scan.receipt)
    : failed
      ? scan.error || 'Try taking the photo again.'
      : 'Keep going. We’ll let you know when it’s ready.'

  return (
    <div className="fixed inset-x-0 bottom-[calc(var(--spacing-tabbar)+12px)] z-30 mx-auto max-w-md px-4">
      <div
        role="status"
        aria-live="polite"
        className="flex items-center gap-3 rounded-card bg-ink px-4 py-3 text-white shadow-lg"
      >
        {!ready && !failed && (
          <span
            aria-hidden="true"
            className="size-5 shrink-0 animate-spin rounded-full border-2 border-white/30 border-t-white"
          />
        )}
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold">{title}</p>
          <p className="truncate text-[13px] text-white/75">{detail}</p>
        </div>
        {ready && (
          <button
            type="button"
            className="rounded-button bg-primary px-3.5 py-2 text-[14px] font-semibold"
            onClick={() =>
              navigate('/app/scan/review', { state: { receipt: scan.receipt, scanId: scan.id } })
            }
          >
            Review
          </button>
        )}
        {failed && (
          <button
            type="button"
            className="rounded-button bg-white/15 px-3.5 py-2 text-[14px] font-semibold"
            onClick={() => {
              resolveScan(scan.id)
              navigate('/app/scan')
            }}
          >
            Try again
          </button>
        )}
        {(ready || failed) && (
          <button
            type="button"
            aria-label="Dismiss"
            className="-mr-1 grid size-8 shrink-0 place-items-center rounded-full text-white/70 hover:bg-white/10"
            onClick={() => resolveScan(scan.id)}
          >
            ✕
          </button>
        )}
      </div>
    </div>
  )
}
