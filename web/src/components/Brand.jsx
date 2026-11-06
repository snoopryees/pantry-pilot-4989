// Logo components from the Figma "Brand (logo components)" section.
// SVGs live in public/brand/ and were exported from Figma; don't redraw or recolour them.
// Figma guidance: use the full mark at 120px and up; below that use the small mark / compact lockups.

const src = (name) => `/brand/${name}.svg`

/** Logo/Mark (robot pilot, light backgrounds). Native size 200×216. */
export function LogoMark({ width = 200, className = '' }) {
  return (
    <img
      src={src('mark')}
      alt=""
      width={width}
      height={Math.round((width * 216) / 200)}
      className={className}
    />
  )
}

/**
 * Logo/Mark reversed (for brand green backgrounds). Native size 240×230.
 * `faded` is the landing-hero instance (12% opacity, no background tile).
 */
export function LogoMarkReversed({ width = 240, faded = false, className = '', style }) {
  return (
    <img
      src={src(faded ? 'hero-mark' : 'mark-reversed')}
      alt=""
      width={width}
      height={Math.round((width * 230) / 240)}
      className={className}
      style={style}
    />
  )
}

/** Logo/App icon small: rounded green tile with the small reversed mark. Native 64×64. */
export function AppIconSmall({ size = 64, className = '' }) {
  return <img src={src('app-icon-small')} alt="" width={size} height={size} className={className} />
}

/**
 * Logo/Lockup compact: small mark + "Pantry Pilot" wordmark.
 * `size` is the mark size in px (Figma: 40 on desktop, 32 in the mobile nav, 28 in the app header).
 */
export function LockupCompact({ size = 40, reversed = false, className = '' }) {
  return (
    <span
      className={`inline-flex items-center ${className}`}
      style={{ gap: size * 0.2 }}
      aria-label="Pantry Pilot"
      role="img"
    >
      <img
        src={src(reversed ? 'lockup-compact-reversed-mark' : 'mark-small')}
        alt=""
        width={size}
        height={size}
      />
      <span
        aria-hidden
        className={`font-display leading-none font-semibold whitespace-nowrap ${
          reversed ? 'text-white' : 'text-primary'
        }`}
        style={{ fontSize: size * 0.65, letterSpacing: '-0.01em' }}
      >
        Pantry Pilot
      </span>
    </span>
  )
}
