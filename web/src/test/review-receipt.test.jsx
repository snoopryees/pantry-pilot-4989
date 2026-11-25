import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { addDays, formatShortDate } from '../lib/expiry'
import { clearPantryCache } from '../lib/usePantry'
import { resetReceiptScanForTest } from '../lib/receiptScan'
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

const scanning = { id: 'scan-1', status: 'reading', receipt: null, error: '' }

/** Answers the receipt scan, the bulk save (unless it should fail) and pantry reads. */
function stubApi({ failSave = false, scan = 'ready', staleLatest = false } = {}) {
  const fetchMock = vi.fn(async (url, options) => {
    // Background scans: the upload answers "reading", the first poll has the result.
    if (url.endsWith('/receipts/scans')) return Response.json(scanning, { status: 202 })
    if (url.endsWith('/receipts/scans/latest')) {
      // `staleLatest`: the API answers before it has heard the scan was resolved.
      if (staleLatest) return Response.json({ ...scanning, status: 'ready', receipt: apiReceipt })
      return new Response(null, { status: 204 })
    }
    if (url.endsWith('/resolve')) return new Response(null, { status: 204 })
    if (url.endsWith('/receipts/scans/scan-1')) {
      if (scan === 'failed')
        return Response.json({ ...scanning, status: 'failed', error: 'Blurry.' })
      return Response.json({ ...scanning, status: 'ready', receipt: apiReceipt })
    }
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

/** Take a photo and tap Use photo on Crop receipt (the corners start at the photo's edges). */
async function takePhoto(user) {
  const router = createMemoryRouter(routes, { initialEntries: ['/app/scan'] })
  render(<RouterProvider router={router} />)
  await screen.findByRole('heading', { name: 'Scan receipt' })
  const photo = new File(['receipt'], 'receipt.jpg', { type: 'image/jpeg' })
  await user.upload(document.querySelectorAll('input[type=file]')[1], photo)
  await screen.findByRole('heading', { name: 'Crop receipt' })
  await user.click(screen.getByRole('button', { name: 'Use photo' }))
  return router
}

/**
 * Scan a photo, as a user would, and land on the review screen: it's read in the background,
 * so the app goes back to Home and the banner's Review opens it. With `direct`, the API is down
 * and the scan screen goes straight to Review with the sample.
 */
async function scanReceipt(user, { direct = false } = {}) {
  const router = await takePhoto(user)
  if (!direct) await user.click(await screen.findByRole('button', { name: 'Review' }))
  await screen.findByRole('heading', { name: 'Review receipt' })
  return router
}

beforeEach(() => {
  resetReceiptScanForTest(10) // poll every 10 ms, not every few seconds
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
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith('/receipts/scans'))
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
    await screen.findByRole('button', { name: 'Review' })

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
    expect(fetchMock.mock.calls.some(([url]) => url.includes('/receipts'))).toBe(false)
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

    expect(screen.getByText('Costco · 3 items read')).toBeInTheDocument()
    expect(screen.getByLabelText(/Bought on/)).toHaveValue(TODAY)
    expect(screen.getByText('Milk 2%, 4 L')).toBeInTheDocument()
    expect(screen.getByText('Butter')).toBeInTheDocument()
    expect(screen.getByText('1 item needs a quick look')).toBeInTheDocument()
    expect(screen.getByText('1 name to check. Tap one to confirm it.')).toBeInTheDocument()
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
      url.includes('/receipts') ? new Response('{}', { status: 500 }) : Response.json([]),
    )
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    await scanReceipt(user, { direct: true })

    expect(screen.getByText('This is a sample receipt')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /to pantry$/ })).toBeDisabled()
    expect(bulkBody(fetchMock)).toBeUndefined()
  })
})

describe('Guessed names', () => {
  it('fills in a guessed name, so confirming it is just Save', async () => {
    const user = userEvent.setup()
    stubApi()
    const guessed = {
      ...line('r1', 'Vienna sausages', {
        storage: 'pantry',
        review: 'name',
        note: 'Read as "VIENNA SAUS". Check the name.',
      }),
      bestBefore: addDays(300),
    }
    const receipt = {
      store: 'Walmart',
      purchasedOn: addDays(0),
      itemsRead: 1,
      needsReview: [guessed],
      matched: [],
    }
    const router = createMemoryRouter(routes, {
      initialEntries: [{ pathname: '/app/scan/review', state: { receipt } }],
    })
    render(<RouterProvider router={router} />)

    await user.click(await screen.findByRole('button', { name: /Vienna sausages/ }))
    const sheet = screen.getByRole('dialog', { name: 'Name this item' })
    expect(within(sheet).getByLabelText('Name')).toHaveValue('Vienna sausages')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(screen.getByRole('button', { name: 'Add 1 item to pantry' })).toBeEnabled()
  })

  it('says how many printed items were not read', async () => {
    const receipt = {
      store: 'Walmart',
      purchasedOn: addDays(0),
      itemsRead: 1,
      itemsPrinted: 3,
      needsReview: [],
      matched: [line('r1', 'Milk')],
    }
    const router = createMemoryRouter(routes, {
      initialEntries: [{ pathname: '/app/scan/review', state: { receipt } }],
    })
    render(<RouterProvider router={router} />)

    expect(await screen.findByText('Walmart · 1 of 3 items read')).toBeInTheDocument()
    expect(screen.getByText("2 items on the receipt weren't read")).toBeInTheDocument()
  })
})

describe('Dates', () => {
  /** Review receipt for these lines, bought `boughtDaysAgo` days ago. */
  function openReview(lines, boughtDaysAgo = 0) {
    const receipt = {
      store: 'Walmart',
      purchasedOn: addDays(-boughtDaysAgo),
      itemsRead: lines.length,
      needsReview: lines.filter((l) => l.review),
      matched: lines.filter((l) => !l.review),
    }
    const router = createMemoryRouter(routes, {
      initialEntries: [{ pathname: '/app/scan/review', state: { receipt } }],
    })
    render(<RouterProvider router={router} />)
  }

  it("says when the receipt's date wasn't read, until a date is picked", async () => {
    openReview([line('r1', 'Milk', { bestBefore: addDays(7) })]) // the screen gets Dates
    const guessed = await screen.findByText(/couldn't read the date on the receipt/)
    expect(guessed).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText(/Bought on/), {
      target: { value: isoDate(addDays(-3)) },
    })
    expect(screen.queryByText(/couldn't read the date/)).not.toBeInTheDocument()
    expect(screen.getByText('Best-before estimates count from this day.')).toBeInTheDocument()
  })

  it('does not question a date read off the receipt', async () => {
    const receipt = {
      store: 'Walmart',
      purchasedOn: addDays(-2),
      dateRead: true,
      itemsRead: 1,
      needsReview: [],
      matched: [line('r1', 'Milk')],
    }
    const router = createMemoryRouter(routes, {
      initialEntries: [{ pathname: '/app/scan/review', state: { receipt } }],
    })
    render(<RouterProvider router={router} />)
    expect(
      await screen.findByText('Best-before estimates count from this day.'),
    ).toBeInTheDocument()
  })

  it('takes the package date for food that spoils fast, and saves it', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    const wieners = line('r1', 'Wieners', {
      bestBefore: addDays(2),
      review: 'date',
      note: 'Spoils fast. Add the package date?',
    })
    openReview([wieners])

    expect(await screen.findByText(/1 item spoils fast/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Wieners/ }))
    const sheet = screen.getByRole('dialog', { name: 'Edit item' })
    const date = within(sheet).getByLabelText(/Best before/)
    expect(date).toHaveValue(isoDate(addDays(2))) // starts at the estimate
    await user.clear(date)
    await user.type(date, isoDate(addDays(12)))
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    expect(screen.queryByText(/spoils fast/)).not.toBeInTheDocument()
    expect(screen.getByText(/^Fridge · best-before /)).toBeInTheDocument() // no longer "est."
    await user.click(screen.getByRole('button', { name: 'Add 1 item to pantry' }))
    await screen.findByRole('heading', { name: 'Pantry' })
    expect(bulkBody(fetchMock)[0].bestBefore).toBe(isoDate(addDays(12)))
  })

  it('moves the estimates with the purchase date, but not a date the user typed', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    openReview([
      line('r1', 'Milk', { bestBefore: addDays(7) }),
      line('r2', 'Wieners', { bestBefore: addDays(5) }),
    ])

    await user.click(await screen.findByRole('button', { name: /Wieners/ }))
    const sheet = screen.getByRole('dialog', { name: 'Edit item' })
    await user.clear(within(sheet).getByLabelText(/Best before/))
    await user.type(within(sheet).getByLabelText(/Best before/), isoDate(addDays(20)))
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    // The receipt was from 3 days ago, not today: milk bought then has 3 fewer days.
    // A date picker sends the whole date at once (it can't be emptied: there's always a date).
    fireEvent.change(screen.getByLabelText(/Bought on/), {
      target: { value: isoDate(addDays(-3)) },
    })
    await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))
    await screen.findByRole('heading', { name: 'Pantry' })

    const [milk, wieners] = bulkBody(fetchMock)
    expect(milk).toMatchObject({
      bestBefore: isoDate(addDays(4)),
      purchasedOn: isoDate(addDays(-3)),
    })
    expect(wieners.bestBefore).toBe(isoDate(addDays(20)))
  })
})

describe('Weighed lines', () => {
  it('shows the weight a receipt gave and saves it as the amount left', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    // Dates as the client hands them over: local Dates, not "YYYY-MM-DD" strings.
    const pork = line('r1', 'Ground pork', { quantity: 896, unit: 'g', bestBefore: addDays(2) })
    const milk = line('r2', 'Milk', { bestBefore: addDays(7) })
    const receipt = {
      store: 'Walmart',
      purchasedOn: addDays(0),
      itemsRead: 2,
      needsReview: [],
      matched: [pork, milk],
    }
    const router = createMemoryRouter(routes, {
      initialEntries: [{ pathname: '/app/scan/review', state: { receipt } }],
    })
    render(<RouterProvider router={router} />)

    expect(await screen.findByText(/Fridge · 896 g · est\. best-before/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))
    await screen.findByRole('heading', { name: 'Pantry' })
    const [savedPork, savedMilk] = bulkBody(fetchMock)
    expect(savedPork).toMatchObject({ name: 'Ground pork', quantity: 896, unit: 'g' })
    expect(savedMilk).not.toHaveProperty('quantity') // no amount on the receipt: not tracked
  })
})

describe('Reading in the background', () => {
  const resolved = (fetchMock) =>
    fetchMock.mock.calls.filter(([url]) => url.endsWith('/receipts/scans/scan-1/resolve'))

  it('goes back to Home while it reads, then the banner opens the receipt', async () => {
    const user = userEvent.setup()
    stubApi()
    const router = await takePhoto(user)

    expect(router.state.location.pathname).toBe('/app')
    expect(await screen.findByText('Costco receipt ready')).toBeInTheDocument()
    expect(screen.getByText('3 items, 1 to check')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Review' }))
    expect(await screen.findByText('Milk 2%, 4 L')).toBeInTheDocument()
  })

  it('resolves the scan once its items are saved, so the banner goes', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    await scanReceipt(user)
    await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))
    await screen.findByRole('heading', { name: 'Pantry' })
    expect(resolved(fetchMock)).toHaveLength(1)
    expect(screen.queryByText('Costco receipt ready')).not.toBeInTheDocument()
  })

  it("says when a receipt couldn't be read, and Try again opens the camera", async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi({ scan: 'failed' })
    await takePhoto(user)

    expect(await screen.findByText("Couldn't read your receipt")).toBeInTheDocument()
    expect(screen.getByText('Blurry.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Scan receipt' })).toBeInTheDocument()
    expect(resolved(fetchMock)).toHaveLength(1)
  })

  it('dismissing the banner resolves the scan', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    await takePhoto(user)
    await screen.findByText('Costco receipt ready')
    await user.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByText('Costco receipt ready')).not.toBeInTheDocument()
    expect(resolved(fetchMock)).toHaveLength(1)
  })

  it('opens the receipt from a "receipt ready" notification', async () => {
    stubApi()
    const router = createMemoryRouter(routes, {
      initialEntries: ['/app/scan/review?scan=scan-1'],
    })
    render(<RouterProvider router={router} />)
    expect(await screen.findByText('Milk 2%, 4 L')).toBeInTheDocument()
    expect(screen.queryByText('This is a sample receipt')).not.toBeInTheDocument()
  })

  it('does not bring the banner back after saving a receipt opened from a notification', async () => {
    // Seen in the demo run-through: Pantry asked for the latest scan before the API had saved
    // the resolve, got the receipt just added, and showed "receipt ready" again.
    const user = userEvent.setup()
    stubApi({ staleLatest: true })
    const router = createMemoryRouter(routes, {
      initialEntries: ['/app/scan/review?scan=scan-1'],
    })
    render(<RouterProvider router={router} />)
    await user.click(await screen.findByRole('button', { name: 'Add 2 items to pantry' }))
    await screen.findByRole('heading', { name: 'Pantry' })
    await new Promise((resolve) => setTimeout(resolve, 50)) // let the latest-scan request answer
    expect(screen.queryByText('Costco receipt ready')).not.toBeInTheDocument()
  })
})
