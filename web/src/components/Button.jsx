import { Link } from 'react-router'

const base =
  'flex w-full items-center justify-center rounded-button px-5 py-3.5 text-base font-semibold transition-colors disabled:opacity-50'

const variants = {
  primary: 'bg-primary text-white hover:bg-primary-dark active:bg-primary-dark',
  secondary: 'border border-line bg-surface text-ink hover:bg-canvas active:bg-canvas',
}

/** Primary/secondary button from the Figma components. Pass `to` to render a router link. */
export default function Button({ variant = 'primary', to, className = '', ...props }) {
  const classes = `${base} ${variants[variant]} ${className}`
  if (to) return <Link to={to} className={classes} {...props} />
  return <button type="button" className={classes} {...props} />
}
