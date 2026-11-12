import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { EMPTY_PREFERENCES } from '../data/preferences'
import { routes } from '../routes'

function renderAt(path) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

const json = (body, status = 200) => new Response(JSON.stringify(body), { status })

/** A fake API that remembers saved preferences. `failSave` makes PUT /me/preferences fail. */
function stubApi({ onboarded, preferences = EMPTY_PREFERENCES, failSave = false }) {
  let me = { onboarded, preferences }
  const fetchMock = vi.fn(async (url, options = {}) => {
    if (url.endsWith('/me/preferences') && options.method === 'PUT') {
      if (failSave) return json({ detail: 'down' }, 500)
      me = { onboarded: true, preferences: JSON.parse(options.body) }
      return json(me)
    }
    if (url.endsWith('/me')) return json(me)
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const savedBody = (fetchMock) => {
  const call = fetchMock.mock.calls.find(([url]) => url.endsWith('/me/preferences'))
  return call && JSON.parse(call[1].body)
}

afterEach(() => vi.unstubAllGlobals())

describe('first sign-in', () => {
  it.each(['/app', '/app/pantry', '/app/scan'])(
    'sends a new user from %s to the preferences prompt',
    async (path) => {
      stubApi({ onboarded: false })
      const router = renderAt(path)

      expect(
        await screen.findByRole('heading', { level: 1, name: 'Any food allergies?' }),
      ).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/app/onboarding')
    },
  )

  it('lets an onboarded user straight in', async () => {
    stubApi({ onboarded: true })
    const router = renderAt('/app')

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Your pantry' }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app')
  })

  it('saves allergies, diet and cuisines, then goes home', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi({ onboarded: false })
    const router = renderAt('/app')

    await user.click(await screen.findByRole('button', { name: 'Peanuts' }))
    await user.type(screen.getByLabelText('Something else?'), ' Kiwi {Enter}')
    expect(screen.getByRole('button', { name: 'Remove kiwi' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Next' }))

    expect(screen.getByRole('heading', { name: 'Do you follow a diet?' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Vegetarian' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))

    await user.click(screen.getByRole('button', { name: 'Thai' }))
    await user.click(screen.getByRole('button', { name: 'Italian' }))
    await user.click(screen.getByRole('button', { name: 'Italian' })) // changed their mind
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Your pantry' }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app')
    expect(savedBody(fetchMock)).toEqual({
      allergies: ['peanut'],
      customAllergies: ['kiwi'],
      diets: ['vegetarian'],
      cuisines: ['thai'],
    })
  })

  it('can go back a step without losing picks', async () => {
    const user = userEvent.setup()
    stubApi({ onboarded: false })
    renderAt('/app/onboarding')

    await user.click(await screen.findByRole('button', { name: 'Eggs' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.click(screen.getByRole('button', { name: 'Back' }))

    expect(screen.getByRole('button', { name: 'Eggs' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('can be skipped, which finishes onboarding with nothing picked', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi({ onboarded: false })
    const router = renderAt('/app')

    await user.click(await screen.findByRole('button', { name: 'Skip for now' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/app'))
    expect(savedBody(fetchMock)).toEqual(EMPTY_PREFERENCES)
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Your pantry' }),
    ).toBeInTheDocument()
  })

  it('stays put and says so when the save fails', async () => {
    const user = userEvent.setup()
    stubApi({ onboarded: false, failSave: true })
    const router = renderAt('/app/onboarding')

    await user.click(await screen.findByRole('button', { name: 'Skip for now' }))

    expect(await screen.findByRole('alert')).toHaveTextContent("didn't save")
    expect(router.state.location.pathname).toBe('/app/onboarding')
  })
})

describe('food preferences settings', () => {
  it('opens from Home', async () => {
    const user = userEvent.setup()
    stubApi({ onboarded: true })
    const router = renderAt('/app')

    await user.click(await screen.findByRole('link', { name: 'Food preferences' }))

    expect(router.state.location.pathname).toBe('/app/settings/preferences')
  })

  it('shows saved preferences and saves changes', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi({
      onboarded: true,
      preferences: { ...EMPTY_PREFERENCES, allergies: ['sesame'], cuisines: ['korean'] },
    })
    renderAt('/app/settings/preferences')

    const sesame = await screen.findByRole('button', { name: 'Sesame' })
    expect(sesame).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Korean' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(sesame)
    await user.click(screen.getByRole('button', { name: 'Vegan' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Saved')
    expect(savedBody(fetchMock)).toEqual({
      ...EMPTY_PREFERENCES,
      diets: ['vegan'],
      cuisines: ['korean'],
    })
  })
})
