// Stands in for src/lib/supabase.js in every test (see setup.js). Starts signed in.
import { vi } from 'vitest'

export const TEST_SESSION = {
  access_token: 'test-token',
  user: { id: 'test-user', email: 'cook@example.com' },
}

let session = TEST_SESSION
const listeners = new Set()

function setSession(next) {
  session = next
  for (const listener of listeners) listener(next ? 'SIGNED_IN' : 'SIGNED_OUT', next)
}

export const supabase = {
  auth: {
    getSession: vi.fn(async () => ({ data: { session } })),
    onAuthStateChange: vi.fn((listener) => {
      listeners.add(listener)
      return { data: { subscription: { unsubscribe: () => listeners.delete(listener) } } }
    }),
    signInWithPassword: vi.fn(async () => {
      setSession(TEST_SESSION)
      return { data: { session: TEST_SESSION }, error: null }
    }),
    signUp: vi.fn(async () => {
      setSession(TEST_SESSION)
      return { data: { session: TEST_SESSION }, error: null }
    }),
    signOut: vi.fn(async () => setSession(null)),
  },
}

export const signInForTest = () => setSession(TEST_SESSION)
export const signOutForTest = () => setSession(null)
