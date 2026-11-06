// Phone frame used on the landing page. It renders a real app screen at its native 390×844 size and
// scales it down, the same way the Figma mockups are half/0.42/0.65-scale copies of the wireframes.
// The screen is inert (no focus, no clicks) and hidden from screen readers.

const SCREEN_W = 390
const SCREEN_H = 844

/**
 * @param {{ scale: number, dark?: boolean, children: React.ReactNode, className?: string }} props
 *   scale: 0.5 = hero (mobile), 0.651 = hero (desktop), 0.42 = "How it works" cards.
 */
export default function PhoneMockup({ scale, dark = false, children, className = '' }) {
  // Figma: 6px bezel up to half scale, 7.44px at 0.651; outer radius = screen radius + bezel.
  const bezel = Math.max(6, 11.43 * scale)
  return (
    <div
      aria-hidden
      className={`inline-flex shrink-0 bg-ink ${className}`}
      style={{ padding: bezel, borderRadius: 40 * scale + bezel }}
    >
      <div
        inert
        className={`relative overflow-hidden ${dark ? 'bg-scan' : 'bg-canvas'}`}
        style={{ width: SCREEN_W * scale, height: SCREEN_H * scale, borderRadius: 40 * scale }}
      >
        <div
          className="absolute top-0 left-0 origin-top-left"
          style={{
            width: SCREEN_W,
            height: SCREEN_H,
            transform: `scale(${scale})`,
            '--app-h': `${SCREEN_H}px`,
            '--status-bar': '52px',
          }}
        >
          {children}
        </div>
      </div>
    </div>
  )
}
