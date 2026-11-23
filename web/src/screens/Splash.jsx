import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, AuthError } from '../api/client'
import { LogoMarkReversed } from '../components/Brand'
import { useAuth } from '../lib/authContext'
import { loadPantry } from '../lib/usePantry'

// Long enough to see the animation; a fast start doesn't flash past the logo.
const MIN_SPLASH_MS = 1200
// After this, offer a way on instead of leaving the user on a spinner (the API may be asleep).
const SLOW_SPLASH_MS = 8000

/**
 * 00 Splash (start_url of the installed app). While it shows, it does the real start-up work:
 * checks the saved login, wakes the API and loads the pantry, then goes on by itself to Login,
 * Onboarding (first sign-in) or Home.
 */
export default function Splash() {
  const { session, loading } = useAuth()
  const navigate = useNavigate()
  const [step, setStep] = useState('Checking your login…')
  const [slow, setSlow] = useState(false)
  const [target, setTarget] = useState('/app')

  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_SPLASH_MS)
    return () => clearTimeout(timer)
  }, [])

  useEffect(() => {
    if (loading) return undefined
    let active = true
    const shown = new Promise((resolve) => setTimeout(resolve, MIN_SPLASH_MS))

    async function start() {
      if (!session) {
        setTarget('/app/login')
        return '/app/login'
      }
      setStep('Loading your pantry…')
      // /me also wakes the API; the pantry is cached, so Home opens with it already there.
      const [me] = await Promise.all([api.getMe(), loadPantry().catch(() => null)])
      const next = me?.onboarded === false ? '/app/onboarding' : '/app'
      if (active) setTarget(next)
      return next
    }

    Promise.all([
      start().catch((err) => (err instanceof AuthError ? '/app/login' : '/app')),
      shown,
    ]).then(([next]) => {
      if (active) navigate(next, { replace: true })
    })
    return () => {
      active = false
    }
  }, [loading, session, navigate])

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center bg-primary px-8 text-center text-white">
      <div className="motion-safe:animate-bob">
        <LogoMarkReversed width={220} />
      </div>
      <h1 className="mt-5 font-display text-[44px] leading-tight font-semibold">Pantry Pilot</h1>
      <p className="mt-5 text-base text-on-primary-muted">
        Your co-pilot for using food before it spoils
      </p>

      <div
        role="progressbar"
        aria-label="Starting Pantry Pilot"
        aria-valuetext={step}
        className="mt-8 h-1.5 w-48 overflow-hidden rounded-full bg-white/20"
      >
        <div className="h-full w-2/5 rounded-full bg-white motion-safe:animate-loading-bar" />
      </div>
      <p className="mt-3 text-[13px] text-on-primary-subtle" aria-live="polite">
        {slow ? 'This is taking longer than usual…' : step}
      </p>
      {slow && (
        <Link
          to={target}
          replace
          className="mt-4 rounded-button bg-white/15 px-5 py-2 text-sm font-semibold text-white"
        >
          Continue anyway
        </Link>
      )}
    </main>
  )
}
