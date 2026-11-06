import { Link } from 'react-router'

// Figma Button/Primary + Button/Secondary: 20×14 padding, 12px radius, 16px semibold.
const base =
  'flex w-full items-center justify-center rounded-button px-5 py-3.5 text-base leading-tight font-semibold whitespace-nowrap transition-colors disabled:opacity-50'

const variants = {
  primary: 'bg-primary text-white hover:bg-primary-dark',
  secondary: 'border border-line bg-surface text-ink hover:bg-canvas',
}

/**
 * Pass `to` for an in-app route, `href` for a plain link (e.g. "#install"), or neither for a button.
 * Buttons are full width by default; add `className="w-auto!"` for an inline button.
 */
export default function Button({ variant = 'primary', to, href, className = '', ...props }) {
  const classes = `${base} ${variants[variant]} ${className}`
  if (to) return <Link to={to} className={classes} {...props} />
  if (href) return <a href={href} className={classes} {...props} />
  return <button type="button" className={classes} {...props} />
}
