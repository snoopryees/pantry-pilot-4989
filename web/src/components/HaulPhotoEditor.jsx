import { useRef } from 'react'
import { moveBox, newBoxAt, resizeBox } from '../lib/boxGeometry'
import { foodName } from '../lib/foodCandidates'

// The checked haul photo on Add loose items, where the user fixes what the detector found:
// tap a box to rename or remove it, tap where a food was missed to draw a new box, and drag the
// selected box (or its corners) to fit. Boxes are { x, y, w, h }, 0–1 of the photo.

const NUDGE = 0.01 // an arrow key moves the selected box 1% (Shift + arrow resizes it)
const KEYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
const CORNERS = [
  { id: 'nw', name: 'Top-left', x: 0, y: 0 },
  { id: 'ne', name: 'Top-right', x: 1, y: 0 },
  { id: 'se', name: 'Bottom-right', x: 1, y: 1 },
  { id: 'sw', name: 'Bottom-left', x: 0, y: 1 },
]

const pct = (fraction) => `${fraction * 100}%`

function caption(item) {
  if (!item.label) return 'Choose food'
  // A fixed name, or Gemini's (it gives no score), shows as the food's name.
  if (item.fixed || item.suggested) return foodName(item.label)
  return `${item.label} ${item.confidence.toFixed(2)}`
}

/**
 * @param {{
 *   photo: string, boxes: { id: string, label: string | null, confidence?: number,
 *     fixed?: boolean, suggested?: boolean, box: { x: number, y: number, w: number, h: number } }[],
 *   selectedId: string | null, onSelect: (id: string | null) => void,
 *   onOpen: (id: string) => void, onCreate: (box: object) => void,
 *   onChange: (id: string, box: object) => void,
 * }} props
 */
export default function HaulPhotoEditor({
  photo,
  boxes,
  selectedId,
  onSelect,
  onOpen,
  onCreate,
  onChange,
}) {
  const frame = useRef(null)
  // { id, corner (null to move), start: { x, y }, box, moved } while a finger is down.
  const drag = useRef(null)

  const pointAt = (e) => {
    const rect = frame.current.getBoundingClientRect()
    if (!rect.width || !rect.height) return null
    return { x: (e.clientX - rect.left) / rect.width, y: (e.clientY - rect.top) / rect.height }
  }

  function startDrag(e, item, corner = null) {
    e.stopPropagation()
    e.currentTarget.setPointerCapture?.(e.pointerId)
    const start = pointAt(e)
    if (start) drag.current = { id: item.id, corner, start, box: item.box, moved: false }
  }

  function onPointerMove(e) {
    const current = drag.current
    if (!current) return
    const point = pointAt(e)
    if (!point) return
    const dx = point.x - current.start.x
    const dy = point.y - current.start.y
    if (Math.abs(dx) + Math.abs(dy) > 0.005) current.moved = true
    onChange(
      current.id,
      current.corner
        ? resizeBox(current.box, current.corner, dx, dy)
        : moveBox(current.box, dx, dy),
    )
  }

  function endDrag() {
    // Clicks fire after pointerup, so keep "moved" for the click handler to read.
    if (drag.current) drag.current = { ...drag.current, done: true }
  }

  /** A tap on the photo itself: put a box down there, or let go of the selected one. */
  function onFrameClick(e) {
    if (selectedId) return onSelect(null)
    const point = pointAt(e)
    const rect = frame.current.getBoundingClientRect()
    // A standard square there, which the screen may swap for a box estimated around the food.
    if (point) onCreate(newBoxAt(point.x, point.y, rect.width / rect.height), point)
  }

  function onBoxClick(e, item) {
    e.stopPropagation()
    const wasDragged = drag.current?.id === item.id && drag.current.moved
    drag.current = null
    if (wasDragged) return
    onSelect(item.id)
    onOpen(item.id)
  }

  function onKeyDown(e, item) {
    const step = KEYS[e.key]
    if (!step || item.id !== selectedId) return
    e.preventDefault()
    const [dx, dy] = [step[0] * NUDGE, step[1] * NUDGE]
    onChange(item.id, e.shiftKey ? resizeBox(item.box, 'se', dx, dy) : moveBox(item.box, dx, dy))
  }

  return (
    <div
      ref={frame}
      className="relative w-full overflow-hidden rounded-card bg-neutral-bg select-none"
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onClick={onFrameClick}
    >
      <img src={photo} alt="Your haul photo" draggable={false} className="block h-auto w-full" />
      {boxes.map((item) => {
        const selected = item.id === selectedId
        const { box } = item
        return (
          <button
            key={item.id}
            type="button"
            aria-label={`${item.label ? foodName(item.label) : 'New box'}. Tap to change what it is${
              selected ? '. Drag, or use the arrow keys, to move it' : ''
            }.`}
            aria-pressed={selected}
            className={`absolute rounded-md border-2 ${item.label ? '' : 'border-dashed'} ${
              selected
                ? 'z-10 touch-none border-white shadow-[0_0_0_2px_var(--color-primary)]'
                : 'border-primary'
            }`}
            style={{ left: pct(box.x), top: pct(box.y), width: pct(box.w), height: pct(box.h) }}
            onPointerDown={selected ? (e) => startDrag(e, item) : undefined}
            onClick={(e) => onBoxClick(e, item)}
            onKeyDown={(e) => onKeyDown(e, item)}
          >
            <span
              className={`absolute -top-5 left-0 rounded px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap text-white ${
                selected ? 'bg-scan' : 'bg-primary'
              }`}
            >
              {caption(item)}
            </span>
          </button>
        )
      })}
      {boxes
        .filter((item) => item.id === selectedId)
        .flatMap((item) =>
          CORNERS.map((corner) => (
            <span
              key={`${item.id}-${corner.id}`}
              aria-hidden="true"
              // A big invisible touch area around a small round handle.
              className="absolute z-20 flex size-11 -translate-1/2 touch-none items-center justify-center"
              style={{
                left: pct(item.box.x + corner.x * item.box.w),
                top: pct(item.box.y + corner.y * item.box.h),
              }}
              onPointerDown={(e) => startDrag(e, item, corner.id)}
              onClick={(e) => e.stopPropagation()}
            >
              <span className="size-4 rounded-full border-2 border-primary bg-white shadow" />
            </span>
          )),
        )}
    </div>
  )
}
