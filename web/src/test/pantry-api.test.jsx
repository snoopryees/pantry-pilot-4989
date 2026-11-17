import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { addDays } from '../lib/expiry'
import { loadPantry } from '../lib/usePantry'
import { routes } from '../routes'
import { signOutForTest } from './fakeSupabase'

const isoDate = (date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

const apiItem = (id, name, days) => ({
  id,
  name,
  storage: 'fridge',
  bestBefore: days == null ? null : isoDate(addDays(days)),
  note: '',
  source: 'manual',
  upc: null,
  purchasedOn: null,
  freezerDays: null,
  thawed: false,
})

function stubApi(items, { failWrites = false, postResult = items[0] } = {}) {
  const fetchMock = vi.fn(async (url, options) => {
    if (options?.method === 'POST') {
      if (failWrites) return new Response('{}', { status: 500 })
      return new Response(JSON.stringify(postResult), { status: 200 })
    }
    return new Response(JSON.stringify(items), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderAt(path) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

afterEach(() => {
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

describe('pantry data from the API', () => {
  it('keeps the same calendar day when parsing API dates', async () => {
    stubApi([{ ...apiItem('a', 'Milk', 1), bestBefore: '2026-11-06' }])

    const [item] = await api.getPantry()

    expect([
      item.bestBefore.getFullYear(),
      item.bestBefore.getMonth(),
      item.bestBefore.getDate(),
    ]).toEqual([2026, 10, 6])
  })

  it('groups real items on the Pantry screen, including undated ones', async () => {
    stubApi([
      apiItem('a', 'Spinach', 1),
      apiItem('b', 'Rice', 30),
      apiItem('c', 'Mystery jar', null),
    ])

    renderAt('/app/pantry')

    expect(await screen.findByText('Spinach')).toBeInTheDocument()
    expect(
      screen.getByText('3 items · best-before estimates from USDA FoodKeeper'),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'No date yet' })).toBeInTheDocument()
  })

  it('tells people when the pantry is empty', async () => {
    stubApi([])

    renderAt('/app/pantry')

    expect(await screen.findByText(/nothing here yet/i)).toBeInTheDocument()
  })

  it.each([
    ['Yes, used it', 'used'],
    ['Tossed it', 'tossed'],
    ['Still have some', 'kept'],
  ])('check-in button "%s" logs %s for the soonest item', async (button, outcome) => {
    const fetchMock = stubApi([apiItem('later', 'Rice', 30), apiItem('soon', 'Spinach, bagged', 1)])
    const router = renderAt('/app/meals/check-in')

    await screen.findByRole('dialog', { name: 'Did you finish the spinach?' })
    await userEvent.click(screen.getByRole('button', { name: button }))

    const post = fetchMock.mock.calls.find(([, options]) => options?.method === 'POST')
    expect(post[0]).toBe('/api/pantry/soon/log')
    expect(JSON.parse(post[1].body)).toEqual({ outcome })
    await waitFor(() => expect(router.state.location.pathname).toBe('/app/meals'))
  })

  it('suggests freezing an item that is about to expire, and moves it when asked', async () => {
    const chicken = { ...apiItem('c', 'Chicken thighs', 1), freezerDays: 270 }
    const frozen = { ...apiItem('c', 'Chicken thighs', 270), storage: 'freezer' }
    const fetchMock = stubApi([chicken], { postResult: frozen })
    renderAt('/app')

    expect(await screen.findByRole('region', { name: 'Freeze to save' })).toHaveTextContent(
      /tomorrow\. Freeze it to keep it about 9 months/,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Freeze it' }))

    await waitFor(() =>
      expect(screen.queryByRole('region', { name: 'Freeze to save' })).not.toBeInTheDocument(),
    )
    const post = fetchMock.mock.calls.find(([, options]) => options?.method === 'POST')
    expect(post[0]).toBe('/api/pantry/c/freeze')
  })

  it('suggests refreezing a thawed item and says it may lose texture', async () => {
    stubApi([{ ...apiItem('c', 'Chicken thighs', 1), freezerDays: 200, thawed: true }])
    renderAt('/app')

    const card = await screen.findByRole('region', { name: 'Freeze to save' })
    expect(card).toHaveTextContent(/keep it about 7 months\. It was thawed in the fridge before/)
  })

  it.each([
    ['it does not freeze well', { freezerDays: null, days: 1 }],
    ['it is not close to expiring', { freezerDays: 270, days: 10 }],
    ['it is past its date', { freezerDays: 270, days: -1 }],
  ])('does not suggest freezing when %s', async (_reason, { freezerDays, days }) => {
    stubApi([{ ...apiItem('a', 'Food', days), freezerDays }])
    renderAt('/app')

    // A past-date item is also listed in the past best-before prompt.
    expect((await screen.findAllByText('Food')).length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: 'Freeze it' })).not.toBeInTheDocument()
  })

  it('thaws a frozen item from the Pantry screen', async () => {
    const frozen = { ...apiItem('p', 'Frozen peas', 200), storage: 'freezer' }
    const thawed = apiItem('p', 'Frozen peas', 3)
    const fetchMock = stubApi([frozen], { postResult: thawed })
    renderAt('/app/pantry')

    await userEvent.click(
      await screen.findByRole('button', { name: 'Thaw Frozen peas in the fridge' }),
    )

    await waitFor(() => expect(screen.queryByRole('button', { name: /^Thaw/ })).toBeNull())
    const post = fetchMock.mock.calls.find(([, options]) => options?.method === 'POST')
    expect(post[0]).toBe('/api/pantry/p/thaw')
  })

  it('stays open and says so when a check-in fails to save', async () => {
    stubApi([apiItem('soon', 'Spinach', 1)], { failWrites: true })
    const router = renderAt('/app/meals/check-in')

    await screen.findByRole('dialog', { name: /did you finish/i })
    await userEvent.click(screen.getByRole('button', { name: 'Tossed it' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/didn't save/i)
    expect(router.state.location.pathname).toBe('/app/meals/check-in')
  })
})

describe('shared pantry cache', () => {
  const pantryGets = (fetchMock) =>
    fetchMock.mock.calls.filter(([url, options]) => url === '/api/pantry' && !options?.method)

  it('loads the pantry once when switching from Home to Pantry', async () => {
    const fetchMock = stubApi([apiItem('a', 'Spinach', 1)])
    const router = renderAt('/app')
    expect(await screen.findByText('Spinach')).toBeInTheDocument()

    await act(() => router.navigate('/app/pantry'))

    expect(await screen.findByText(/^1 items/)).toBeInTheDocument()
    expect(pantryGets(fetchMock)).toHaveLength(1)
  })

  it('drops an item from every screen once the check-in says it was used', async () => {
    stubApi([apiItem('later', 'Rice', 30), apiItem('soon', 'Spinach, bagged', 1)])
    const router = renderAt('/app/meals/check-in')

    await screen.findByRole('dialog', { name: 'Did you finish the spinach?' })
    await userEvent.click(screen.getByRole('button', { name: 'Yes, used it' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/app/meals'))
    await act(() => router.navigate('/app/pantry'))

    expect(await screen.findByText('Rice')).toBeInTheDocument()
    expect(screen.queryByText('Spinach, bagged')).not.toBeInTheDocument()
  })

  it('forgets the pantry on sign-out, so the next user never sees it', async () => {
    stubApi([apiItem('a', 'Spinach', 1)])
    renderAt('/app/pantry')
    expect(await screen.findByText('Spinach')).toBeInTheDocument()

    await act(async () => signOutForTest())

    await waitFor(() => expect(screen.queryByText('Spinach')).not.toBeInTheDocument())
    // A still-cached copy would come back without fetching; an empty cache asks the API again.
    stubApi([])
    expect(await loadPantry()).toEqual([])
  })
})

describe('past best-before prompt', () => {
  const posts = (fetchMock) =>
    fetchMock.mock.calls
      .filter(([, options]) => options?.method === 'POST')
      .map(([url, options]) => [url, JSON.parse(options.body)])

  it('lists past-date items, oldest first, and leaves out today, freezer and undated food', async () => {
    stubApi([
      apiItem('a', 'Milk', -1),
      apiItem('b', 'Spinach', -3),
      apiItem('c', 'Bread', 0),
      apiItem('d', 'Rice', null),
      { ...apiItem('e', 'Frozen peas', -5), storage: 'freezer' },
    ])
    renderAt('/app')

    const dialog = await screen.findByRole('dialog', { name: '2 items are past best-before' })
    const names = within(dialog)
      .getAllByRole('listitem')
      .map((row) => row.querySelector('p').textContent)
    expect(names).toEqual(['Spinach', 'Milk'])
  })

  it('throws an item away and closes once nothing is left', async () => {
    const fetchMock = stubApi([apiItem('a', 'Milk', -1)])
    renderAt('/app')

    await userEvent.click(await screen.findByRole('button', { name: 'Throw away Milk' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(posts(fetchMock)).toEqual([['/api/pantry/a/log', { outcome: 'tossed' }]])
  })

  it('moves a still-good item to tomorrow and keeps it in the pantry', async () => {
    const fetchMock = stubApi([apiItem('a', 'Milk', -1), apiItem('b', 'Spinach', -2)], {
      postResult: apiItem('a', 'Milk', 1),
    })
    renderAt('/app/pantry')

    await userEvent.click(await screen.findByRole('button', { name: 'Milk is still good' }))

    const dialog = await screen.findByRole('dialog', { name: '1 item is past best-before' })
    expect(within(dialog).queryByText('Milk')).not.toBeInTheDocument()
    expect(posts(fetchMock)).toEqual([['/api/pantry/a/log', { outcome: 'still_good' }]])
    expect(screen.getAllByText('Milk').length).toBeGreaterThan(0)
  })

  it('shows an error and keeps the item when the save fails', async () => {
    stubApi([apiItem('a', 'Milk', -1)], { failWrites: true })
    renderAt('/app')

    await userEvent.click(await screen.findByRole('button', { name: 'Milk is still good' }))

    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    expect(screen.getByRole('button', { name: 'Throw away Milk' })).toBeEnabled()
  })

  it('Later hides it for the rest of the visit', async () => {
    stubApi([apiItem('a', 'Milk', -1)])
    renderAt('/app')

    await userEvent.click(await screen.findByRole('button', { name: 'Later' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(sessionStorage.getItem('pp-expired-later')).toBe('yes')
  })
})
