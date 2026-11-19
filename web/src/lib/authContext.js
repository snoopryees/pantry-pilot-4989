import { createContext, useContext } from 'react'
import { disablePush } from './push'
import { forgetReceiptScan } from './receiptScan'
import { supabase } from './supabase'

export const AuthContext = createContext({ session: null, loading: false })

/** { session, loading }. `session.user.email` is the signed-in email. */
export const useAuth = () => useContext(AuthContext)

/** Signing out also stops this device's notifications, so the next person to sign in on it never
 * gets them. */
export async function signOut() {
  await disablePush().catch(() => {})
  forgetReceiptScan()
  return supabase?.auth.signOut()
}
