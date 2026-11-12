import { createContext, useContext } from 'react'
import { supabase } from './supabase'

export const AuthContext = createContext({ session: null, loading: false })

/** { session, loading }. `session.user.email` is the signed-in email. */
export const useAuth = () => useContext(AuthContext)

export const signOut = () => supabase?.auth.signOut()
