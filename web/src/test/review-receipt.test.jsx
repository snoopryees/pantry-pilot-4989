import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { addDays, formatShortDate } from '../lib/expiry'
import { clearPantryCache } from '../lib/usePantry'
import { routes } from '../routes'

const isoDate = (date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

const TODAY = isoDate(addDays(0))

const line = (id, name, extra = {}) => ({
  id,
  name,
  storage: 'fridge',
  bestBefore: isoDate(addDays(7)),
  source: 'upc',
  upc: null,
  note: '',
  review: null,
  ...extra,
})

/** What POST /receipts sends. */
const apiReceipt = {
  store: 'Costco',
  purchasedOn: TODAY,
  itemsRead: 3,
  needsReview: [
    line('r1', 'Unknown item', {
      storage: 'pantry',
      bestBefore: null,
      upc: '0628915004417',
      note: 'UPC 0628915004417 not in Open Food Facts',
      review: 'name',
    }),
  ],
  matched: [line('m1', 'Milk 2%, 4 L', { upc: '0055872004004' }), line('m2', 'Butter')],
}

const savedItem = (body, i) => ({
  ...body,
  id: `saved-${i}`,
  bestBefore: body.bestBefore ?? isoDate(addDays(30)),
  freezerDays: null,
  thawed: false,
})

/** Answers the receipt upload, the bulk save (unless it should fail) and pantry reads. */
function stubApi({ failSave = false } = {}) {
  const fetchMock = vi.fn(async (url, options) => {
    if (url.endsWith('/receipts')) return Response.json(apiReceipt)
    if (url.endsWith('/pantry/bulk')) {
      if (failSave) return new Response('{}', { status: 500 })
      return Response.json(JSON.parse(options.body).map(savedItem), { status: 201 })
    }
    if (url.endsWith('/pantry')) return Response.json([])
    return Response.json({})
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const bulkBody = (fetchMock) => {
  const call = fetchMock.mock.calls.find(([url]) => url.endsWith('/pantry/bulk'))
  return call && JSON.parse(call[1].body)
}

/** Scan a photo, as a user would, and land on the review screen. */
async function scanReceipt(user) {
  const router = createMemoryRouter(routes, { initialEntries: ['/app/scan'] })
  render(<RouterProvider router={router} />)
  await screen.findByRole('heading', { name: 'Scan receipt' })
  const photo = new File(['receipt'], 'receipt.jpg', { type: 'image/jpeg' })
  await user.upload(document.querySelectorAll('input[type=file]')[1], photo)
  // Crop receipt: the corners start at the photo's edges, so a good photo is one tap.
  await screen.findByRole('heading', { name: 'Crop receipt' })
  await user.click(screen.getByRole('button', { name: 'Use photo' }))
  await screen.findByRole('heading', { name: 'Review receipt' })
  return router
}

beforeEach(() => {
  // jsdom has no object URLs; Crop receipt shows the photo through one.
  URL.createObjectURL = vi.fn(() => 'blob:receipt')
  URL.revokeObjectURL = vi.fn()
})

afterEach(() => {
  vi.unstubAllGlobals()
  clearPantryCache()
})

describe('Crop receipt', () => {
  const sentCorners = (fetchMock) => {
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith('/receipts'))
    return JSON.parse(call[1].body.get('corners'))
  }

  it('sends the photo edges when the photo is used as it is', async () => {
    const fetchMock = stubApi()
    await scanReceipt(userEvent.setup())
    expect(sentCorners(fetchMock)).toEqual([
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 1],
    ])
  })

  it('moves a corner with the arrow keys and sends the new crop', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    render(
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/app/scan'] })} />,
    )
    await screen.findByRole('heading', { name: 'Scan receipt' })
    const photo = new File(['receipt'], 'receipt.jpg', { type: 'image/jpeg' })
    await user.upload(document.querySelectorAll('input[type=file]')[1], photo)

    const topLeft = await screen.findByRole('button', { name: /^Top-left corner/ })
    topLeft.focus()
    await user.keyboard('{ArrowRight}{ArrowRight}{ArrowDown}')
    await user.click(screen.getByRole('button', { name: 'Use photo' }))
    await screen.findByRole('heading', { name: 'Review receipt' })

    const [[x, y], ...rest] = sentCorners(fetchMock)
    expect(x).toBeCloseTo(0.02)
    expect(y).toBeCloseTo(0.01)
    expect(rest).toEqual([
      [1, 0],
      [1, 1],
      [0, 1],
    ])
  })

  it('goes back to the camera on Retake without uploading', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    render(
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/app/scan'] })} />,
    )
    await screen.findByRole('heading', { name: 'Scan receipt' })
    const photo = new File(['receipt'], 'receipt.jpg', { type: 'image/jpeg' })
    await user.upload(document.querySelectorAll('input[type=file]')[1], photo)
    await screen.findByRole('heading', { name: 'Crop receipt' })

    await user.click(screen.getAllByRole('button', { name: 'Retake' })[0])
    expect(await screen.findByRole('heading', { name: 'Scan receipt' })).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/receipts'))).toBe(false)
  })
})

describe('formatShortDate', () => {
  const today = new Date(2026, 10, 13)

  it('leaves the year off dates in this year', () => {
    expect(formatShortDate(new Date(2026, 11, 13), today)).toBe('Dec 13')
  })

  it('shows the year on dates outside this year, so rice a year out does not look like today', () => {
    expect(formatShortDate(new Date(2027, 10, 13), today)).toBe('Nov 13, 2027')
  })
})

describe('Review receipt', () => {
  it('shows the lines read from the uploaded photo', async () => {
    stubApi()
    await scanReceipt(userEvent.setup())

    expect(screen.getByText(/^Costco · .* · 3 items read$/)).toBeInTheDocument()
    expect(screen.getByText('Milk 2%, 4 L')).toBeInTheDocument()
    expect(screen.getByText('Butter')).toBeInTheDocument()
    expect(screen.getByText('1 item needs a quick look')).toBeInTheDocument()
    // The unknown item can't be added until it has a name.
    expect(screen.getByRole('button', { name: 'Add 2 items to pantry' })).toBeEnabled()
  })

  it('saves the confirmed items in one request and opens the pantry', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    const router = await scanReceipt(user)

    await user.click(screen.getByRole('button', { name: /Unknown item/ }))
    const sheet = screen.getByRole('dialog', { name: 'Name this item' })
    await user.type(within(sheet).getByLabelText('Name'), 'Oat milk')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    await user.click(screen.getByRole('button', { name: /Butter/ }))
    await user.click(screen.getByRole('button', { name: "Don't add this item" }))

    await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))

    expect(await screen.findByRole('heading', { name: 'Pantry' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app/pantry')
    expect(bulkBody(fetchMock)).toEqual([
      {
        name: 'Oat milk',
        storage: 'pantry',
        bestBefore: null, // estimated by the API from the purchase date
        source: 'upc',
        upc: '0628915004417',
        purchasedOn: TODAY,
        note: expect.stringMatching(/^bought /),
      },
      {
        name: 'Milk 2%, 4 L',
        storage: 'fridge',
        bestBefore: isoDate(addDays(7)),
        source: 'upc',
        upc: '0055872004004',
        purchasedOn: TODAY,
        note: expect.stringMatching(/^bought /),
      },
    ])
    expect(await screen.findByText('Oat milk')).toBeInTheDocument()
  })

  it('stays on the receipt and says so when saving fails', async () => {
    const user = userEvent.setup()
    stubApi({ failSave: true })
    const router = await scanReceipt(user)

    await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))

    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    expect(router.state.location.pathname).toBe('/app/scan/review')
    expect(screen.getByRole('button', { name: 'Add 2 items to pantry' })).toBeEnabled()
  })

  it('never saves the sample receipt shown when the upload fails', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.fn(async (url) =>
      url.endsWith('/receipts') ? new Response('{}', { status: 500 }) : Response.json([]),
    )
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    await scanReceipt(user)

    expect(screen.getByText('This is a sample receipt')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /to pantry$/ })).toBeDisabled()
    expect(bulkBody(fetchMock)).toBeUndefined()
  })
})
