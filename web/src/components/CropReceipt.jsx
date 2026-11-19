import { useRef, useState } from 'react'
import Button from './Button'

// Top-left, top-right, bottom-right, bottom-left, as 0–1 of the photo. They start at the photo's
// edges, so a photo that already fills the frame is one tap on Use photo.
const PHOTO_EDGES = [
  [0, 0],
  [1, 0],
  [1, 1],
  [0, 1],
]
const NAMES = ['Top-left corner', 'Top-right corner', 'Bottom-right corner', 'Bottom-left corner']
const NUDGE = 0.01 // an arrow key moves a corner 1% of the photo
const KEYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }

const clamp = (value) => Math.min(1, Math.max(0, value))

/**
 * After a receipt photo: drag the four corners to the receipt's edges. The reader reads a
 * cropped receipt far better (it was trained on them); the API cuts it out and squares it up.
 */
export default function CropReceipt({ url, onRetake, onUse }) {
  const [corners, setCorners] = useState(PHOTO_EDGES)
  const [sent, setSent] = useState(false)
  const frame = useRef(null)
  const dragging = useRef(null)

  function moveTo(index, x, y) {
    setCorners((all) => all.map((point, i) => (i === index ? [clamp(x), clamp(y)] : point)))
  }

  function onPointerMove(e) {
    if (dragging.current === null) return
    const box = frame.current.getBoundingClientRect()
    if (!box.width || !box.height) return
    moveTo(dragging.current, (e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height)
  }

  function onKeyDown(index, e) {
    const step = KEYS[e.key]
    if (!step) return
    e.preventDefault()
    const [x, y] = corners[index]
    moveTo(index, x + step[0] * NUDGE, y + step[1] * NUDGE)
  }

  function use() {
    setSent(true)
    onUse(corners)
  }

  const outline = corners.map(([x, y]) => `${x},${y}`).join(' ')

  return (
    <main className="mx-auto flex min-h-(--app-h) max-w-md flex-col items-center gap-4 bg-scan px-5 pt-[max(env(safe-area-inset-top),56px)] pb-[max(env(safe-area-inset-bottom),32px)] text-white">
      <div className="flex w-full items-center justify-between">
        <button type="button" className="text-[15px] font-medium" onClick={onRetake}>
          Retake
        </button>
        <h1 className="text-base font-semibold">Crop receipt</h1>
        <span className="w-14" aria-hidden="true" />
      </div>

      <p className="text-center text-[14px] text-scan-muted">
        Drag the corners to the edges of the receipt
      </p>

      <div
        ref={frame}
        className="relative touch-none select-none"
        onPointerMove={onPointerMove}
        onPointerUp={() => (dragging.current = null)}
        onPointerCancel={() => (dragging.current = null)}
      >
        {url && (
          <img
            src={url}
            alt="Your receipt photo"
            draggable={false}
            className="block max-h-[62vh] w-auto max-w-full rounded-md"
          />
        )}
        <svg
          className="pointer-events-none absolute inset-0 size-full"
          viewBox="0 0 1 1"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {/* Dim everything outside the receipt. */}
          <path
            d={`M0 0H1V1H0Z M${outline.replaceAll(' ', ' L')}Z`}
            fillRule="evenodd"
            className="fill-black/55"
          />
          <polygon
            points={outline}
            fill="none"
            vectorEffect="non-scaling-stroke"
            className="stroke-white"
            strokeWidth="2"
          />
        </svg>
        {corners.map(([x, y], i) => (
          <button
            key={NAMES[i]}
            type="button"
            aria-label={`${NAMES[i]}. Drag, or use the arrow keys.`}
            className="absolute size-9 -translate-1/2 touch-none rounded-full border-2 border-white bg-primary/80 shadow-lg focus-visible:outline-2 focus-visible:outline-white"
            style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture?.(e.pointerId)
              dragging.current = i
            }}
            onKeyDown={(e) => onKeyDown(i, e)}
          />
        ))}
      </div>

      <div className="mt-auto flex w-full gap-3">
        <Button variant="secondary" onClick={onRetake}>
          Retake
        </Button>
        <Button onClick={use} disabled={sent}>
          {sent ? 'Reading receipt…' : 'Use photo'}
        </Button>
      </div>
    </main>
  )
}
