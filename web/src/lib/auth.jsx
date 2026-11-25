import { useEffect, useState } from 'react'
import { Navigate, Outlet, ScrollRestoration, useLocation } from 'react-router'
import Button from '../components/Button'
import { AuthContext, useAuth } from './authContext'
import { supabase } from './supabase'
import { setPantryOwner } from './usePantry'

/** The check-in sheet opens over Meals at its own URL, so Meals keeps one scroll position. */
const scrollKey = (location) =>
  location.pathname.startsWith('/app/meals') ? '/app/meals' : location.key

/** Root route element: tracks the Supabase session for every screen below it. */
export function AuthProvider() {
  const [state, setState] = useState({ session: null, loading: Boolean(supabase) })

  useEffect(() => {
    if (!supabase) return undefined
    let active = true
    const update = (session) => {
      if (!active) return
      // Signing out, or in as someone else, drops the cached pantry.
      setPantryOwner(session?.user?.id ?? null)
      setState({ session, loading: false })
    }
    supabase.auth.getSession().then(({ data }) => update(data.session))
    const { data } = supabase.auth.onAuthStateChange((_event, session) => update(session))
    return () => {
      active = false
      data.subscription.unsubscribe()
    }
  }, [])

  return (
    <AuthContext.Provider value={state}>
      <Outlet />
      {/* A new screen opens at its top, not at the last screen's scroll (Add to pantry used to
          land at the bottom of Pantry); Back returns to where you were. */}
      <ScrollRestoration getKey={scrollKey} />
    </AuthContext.Provider>
  )
}

/** Layout route: signed-out visitors go to the login screen, then come back here after. */
export function RequireAuth() {
  const { session, loading } = useAuth()
  const location = useLocation()
  if (loading) return <SigningIn />
  if (!session) return <Navigate to="/app/login" replace state={{ from: location }} />
  return <Outlet />
}

const SLOW_SIGN_IN_MS = 6000

/**
 * Blank while the saved login is checked (usually a moment), but if Supabase doesn't answer
 * (no internet, a dropped connection), say so instead of leaving a blank screen forever.
 */
function SigningIn() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_SIGN_IN_MS)
    return () => clearTimeout(timer)
  }, [])
  if (!slow) return null
  return (
    <main className="mx-auto flex min-h-(--app-h) max-w-md flex-col items-center justify-center gap-3 px-6 text-center">
      <p className="text-lg font-semibold">Still signing you in…</p>
      <p className="text-sm text-ink-muted">
        The login server isn&apos;t answering. Check your internet connection, then try again.
      </p>
      <Button className="mt-2 w-auto!" onClick={() => window.location.reload()}>
        Try again
      </Button>
    </main>
  )
}
