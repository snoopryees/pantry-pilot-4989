import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { addDays } from '../lib/expiry'
import { countChanges, countFoods, countLabel } from '../lib/produceCount'
import { clearPantryCache } from '../lib/usePantry'
import { routes } from '../routes'

// The real detector needs ONNX Runtime and a model file, so tests stand in for it.
const detector = vi.hoisted(() => {
  class DetectorUnavailable extends Error {}
  return {
    DetectorUnavailable,
    detect: vi.fn(async () => []),
    captureFrame: vi.fn(),
    detectFile: vi.fn(),
    loadDetector: vi.fn(),
  }
})
vi.mock('../lib/detector', () => detector)

const box = { x: 0.1, y: 0.1, w: 0.2, h: 0.2 }
const seen = (...labels) => labels.map((label, i) => ({ id: `d${i}`, label, confidence: 0.9, box }))

const line = (id, name, extra = {}) => ({
  id,
  name,
  storage: 'pantry',
  bestBefore: addDays(5),
  source: 'plu',
  upc: '4011',
  note: '',
  review: null,
  quantity: 1200,
  unit: 'g',
  ...extra,
})

describe('which receipt lines can be counted', () => {
  it.each([
    ['Bananas', 'banana'],
    ['Gala apples', 'apple'],
    ['Russet potatoes', 'potato'],
    ['Sweet potatoes', 'sweet_potato'],
    ['Red bell peppers', 'bell_pepper'],
    ['Peaches', 'peach'],
    ['Pineapple', 'pineapple'], // not "apple"
    ['Cantaloupe', null], // not a food the detector knows
  ])('%s is counted as %s', (name, label) => {
    expect(countLabel(line('l1', name))).toBe(label)
  })

  it('counts only produce, not packaged food with the same word', () => {
    expect(countLabel(line('l1', 'Apple juice', { source: 'upc' }))).toBeNull()
    expect(countLabel(line('l1', 'Bananas', { removed: true }))).toBeNull()
  })

  it('gives the count to the first line of a food, not every one', () => {
    const lines = [line('a', 'Bananas'), line('b', 'Bananas'), line('c', 'Gala apples')]
    expect(countChanges(lines, countFoods(seen('banana', 'banana', 'banana')))).toEqual({
      a: { quantity: 3, unit: 'count', counted: true },
    })
  })
})

const receipt = {
  store: 'Walmart',
  purchasedOn: addDays(0),
  dateRead: true,
  itemsRead: 3,
  needsReview: [],
  matched: [
    line('p1', 'Bananas'),
    line('p2', 'Gala apples', { quantity: 905 }),
    line('p3', 'Russet potatoes', { quantity: 2270 }),
    line('m1', 'Milk 2%, 4 L', { source: 'upc', upc: '0055872004004', quantity: 4000, unit: 'ml' }),
  ],
}

function stubApi({ gemini = [] } = {}) {
  const fetchMock = vi.fn(async (url, options) => {
    if (url.endsWith('/hauls/identify')) {
      return gemini ? Response.json({ detections: gemini }) : new Response('{}', { status: 503 })
    }
    if (url.endsWith('/pantry/bulk')) {
      const body = JSON.parse(options.body)
      return Response.json(
        body.map((b, i) => ({ ...b, id: `s${i}`, freezerDays: null, thawed: false })),
        { status: 201 },
      )
    }
    if (url.endsWith('/pantry')) return Response.json([])
    return Response.json({})
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function openReview() {
  const router = createMemoryRouter(routes, {
    initialEntries: [{ pathname: '/app/scan/review', state: { receipt } }],
  })
  render(<RouterProvider router={router} />)
  await screen.findByRole('heading', { name: 'Review receipt' })
}

async function takePhoto(user) {
  const photo = new File(['produce'], 'produce.jpg', { type: 'image/jpeg' })
  await user.upload(screen.getByLabelText('Produce photo'), photo)
}

const saved = (fetchMock) =>
  JSON.parse(fetchMock.mock.calls.find(([url]) => url.endsWith('/pantry/bulk'))[1].body)

beforeEach(() => {
  detector.detectFile.mockImplementation(async (file) => ({
    photo: file,
    detections: seen('banana', 'banana', 'banana', 'banana', 'banana', 'banana', 'apple', 'apple'),
  }))
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  clearPantryCache()
})

describe('Count your produce', () => {
  it('offers to count the produce sold by weight', async () => {
    stubApi()
    await openReview()

    expect(screen.getByText('Count your produce')).toBeInTheDocument()
    expect(screen.getByText(/bananas, gala apples and russet potatoes by weight/)).toBeTruthy()
  })

  it('saves how many the photo shows instead of the weight', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    await openReview()

    await takePhoto(user)

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Counted 6 bananas and 2 gala apples. Not in the photo, so kept by weight: russet potatoes.',
    )
    await user.click(screen.getByRole('button', { name: 'Add 4 items to pantry' }))
    await screen.findByRole('heading', { name: 'Pantry' })
    const amounts = Object.fromEntries(saved(fetchMock).map((b) => [b.name, [b.quantity, b.unit]]))
    expect(amounts).toEqual({
      Bananas: [6, 'count'],
      'Gala apples': [2, 'count'],
      'Russet potatoes': [2270, 'g'],
      'Milk 2%, 4 L': [4000, 'ml'],
    })
  })

  it('asks Gemini when the detector finds nothing', async () => {
    const user = userEvent.setup()
    detector.detectFile.mockImplementation(async (file) => ({ photo: file, detections: [] }))
    stubApi({ gemini: seen('potato', 'potato', 'potato') })
    await openReview()

    await takePhoto(user)

    expect(await screen.findByRole('status')).toHaveTextContent('Counted 3 russet potatoes.')
  })

  it('names a single piece in the singular', async () => {
    const user = userEvent.setup()
    detector.detectFile.mockImplementation(async (file) => ({
      photo: file,
      detections: seen('banana'),
    }))
    stubApi()
    await openReview()

    await takePhoto(user)

    expect(await screen.findByRole('status')).toHaveTextContent('Counted 1 banana.')
  })

  it('keeps the weights when nothing in the photo matches', async () => {
    const user = userEvent.setup()
    detector.detectFile.mockImplementation(async (file) => ({ photo: file, detections: [] }))
    stubApi({ gemini: null })
    await openReview()

    await takePhoto(user)

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent("couldn't spot any of them"),
    )
  })

  it('is not offered when the receipt has no produce', async () => {
    stubApi()
    const router = createMemoryRouter(routes, {
      initialEntries: [
        {
          pathname: '/app/scan/review',
          state: { receipt: { ...receipt, matched: [receipt.matched[3]] } },
        },
      ],
    })
    render(<RouterProvider router={router} />)
    await screen.findByRole('heading', { name: 'Review receipt' })
    expect(screen.queryByText('Count your produce')).not.toBeInTheDocument()
  })
})
