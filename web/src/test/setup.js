import '@testing-library/jest-dom/vitest'
import { beforeEach, vi } from 'vitest'
import { clearPantryCache } from '../lib/usePantry'
import { signInForTest } from './fakeSupabase'

// No test talks to a real Supabase project. Each test starts signed in, with no cached pantry.
vi.mock('../lib/supabase', () => import('./fakeSupabase'))

beforeEach(() => {
  vi.clearAllMocks()
  clearPantryCache()
  signInForTest()
})
