import '@testing-library/jest-dom/vitest'
import { beforeEach, vi } from 'vitest'
import { signInForTest } from './fakeSupabase'

// No test talks to a real Supabase project. Each test starts signed in.
vi.mock('../lib/supabase', () => import('./fakeSupabase'))

beforeEach(() => {
  vi.clearAllMocks()
  signInForTest()
})
