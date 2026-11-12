import { useEffect, useState } from 'react'
import { Navigate, Outlet } from 'react-router'
import { api } from '../api/client'
import { loadPantry } from './usePantry'

/**
 * Layout route inside RequireAuth: a user who hasn't answered the first-sign-in prompt
 * (allergies, diet, cuisines) is sent to /app/onboarding before anything else.
 */
export function RequireOnboarding() {
  const [me, setMe] = useState(undefined)

  useEffect(() => {
    let active = true
    // Start loading the pantry alongside /me, so the first screen doesn't wait for both in turn.
    loadPantry().catch(() => {})
    api
      .getMe()
      .then((result) => active && setMe(result))
      // Only a login error gets here; RequireAuth is already sending them to the login screen.
      .catch(() => active && setMe(null))
    return () => {
      active = false
    }
  }, [])

  if (me === undefined) return null
  if (me?.onboarded === false) return <Navigate to="/app/onboarding" replace />
  return <Outlet />
}
