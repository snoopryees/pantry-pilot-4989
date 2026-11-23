import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { routes } from '../routes'
import { signOutForTest, supabase } from './fakeSupabase'

function renderAt(path) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

const stubFetch = (status, body = []) => {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe('login', () => {
  it.each(['/app', '/app/pantry', '/app/meals/check-in', '/app/scan'])(
    'sends signed-out visitors from %s to the login screen',
    async (path) => {
      signOutForTest()
      const router = renderAt(path)

      expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/app/login')
    },
  )

  it.each(['/', '/app/welcome'])('keeps %s public', (path) => {
    signOutForTest()
    const router = renderAt(path)
    expect(router.state.location.pathname).toBe(path)
  })

  it('the splash screen loads, then sends a signed-out visitor to the login screen', async () => {
    signOutForTest()
    const router = renderAt('/app/welcome')

    expect(screen.getByRole('progressbar', { name: 'Starting Pantry Pilot' })).toBeInTheDocument()
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Sign in' }, { timeout: 3000 }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app/login')
  })

  it('the splash screen loads the pantry, then opens Home for a signed-in user', async () => {
    const fetchMock = stubFetch(200, { onboarded: true, preferences: {} })
    const router = renderAt('/app/welcome')

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Your pantry' }, { timeout: 3000 }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app')
    const urls = fetchMock.mock.calls.map(([url]) => String(url))
    expect(urls.some((url) => url.endsWith('/me'))).toBe(true)
  })

  it('the splash screen sends a first sign-in to onboarding', async () => {
    stubFetch(200, { onboarded: false, preferences: {} })
    const router = renderAt('/app/welcome')

    await waitFor(() => expect(router.state.location.pathname).toBe('/app/onboarding'), {
      timeout: 3000,
    })
  })

  it('signs in and returns to the page the visitor wanted', async () => {
    stubFetch(200)
    signOutForTest()
    const router = renderAt('/app/pantry')

    await userEvent.type(await screen.findByLabelText('Email'), 'cook@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'hunter22')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(supabase.auth.signInWithPassword).toHaveBeenCalledWith({
      email: 'cook@example.com',
      password: 'hunter22',
    })
    await waitFor(() => expect(router.state.location.pathname).toBe('/app/pantry'))
  })

  it('creates an account', async () => {
    stubFetch(200)
    signOutForTest()
    renderAt('/app/login')

    await userEvent.click(await screen.findByRole('button', { name: 'Create an account' }))
    await userEvent.type(screen.getByLabelText('Email'), 'new@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'longenough')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect(supabase.auth.signUp).toHaveBeenCalledWith({
      email: 'new@example.com',
      password: 'longenough',
    })
  })

  it('shows the error Supabase gives back', async () => {
    signOutForTest()
    supabase.auth.signInWithPassword.mockResolvedValueOnce({
      data: { session: null },
      error: { message: 'Invalid login credentials' },
    })
    renderAt('/app/login')

    await userEvent.type(await screen.findByLabelText('Email'), 'cook@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid login credentials')
  })

  it('signs out from the Profile tab', async () => {
    stubFetch(200)
    const router = renderAt('/app/profile')

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/app/login'))
  })
})

describe('API calls', () => {
  it('send the access token', async () => {
    const fetchMock = stubFetch(200)

    await api.getPantry()

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer test-token')
  })

  it('go to the login screen on a 401 instead of showing mock food', async () => {
    stubFetch(401, { detail: 'Invalid or expired login' })
    const router = renderAt('/app/pantry')

    await waitFor(() => expect(router.state.location.pathname).toBe('/app/login'))
    expect(supabase.auth.signOut).toHaveBeenCalled()
    expect(screen.queryByText('Spinach, bagged')).not.toBeInTheDocument()
  })
})

describe('a login server that never answers', () => {
  afterEach(() => vi.useRealTimers())

  it('says so after a few seconds instead of a blank screen', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    supabase.auth.getSession.mockImplementationOnce(() => new Promise(() => {}))
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/app'] })} />)

    expect(screen.queryByText('Still signing you in…')).not.toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(6000)
    expect(await screen.findByText('Still signing you in…')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})
