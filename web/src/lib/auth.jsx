import { useEffect, useState } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { AuthContext, useAuth } from './authContext'
import { supabase } from './supabase'
import { setPantryOwner } from './usePantry'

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
    </AuthContext.Provider>
  )
}

/** Layout route: signed-out visitors go to the login screen, then come back here after. */
export function RequireAuth() {
  const { session, loading } = useAuth()
  const location = useLocation()
  if (loading) return null
  if (!session) return <Navigate to="/app/login" replace state={{ from: location }} />
  return <Outlet />
}
