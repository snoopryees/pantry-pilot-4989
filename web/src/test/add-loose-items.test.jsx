import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { isoDate } from '../api/client'
import { addDays } from '../lib/expiry'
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

const TODAY = isoDate(addDays(0))

const found = [
  { id: 'd1', label: 'banana', confidence: 0.94, box: { x: 0.1, y: 0.2, w: 0.3, h: 0.4 } },
  { id: 'd2', label: 'tomato', confidence: 0.91, box: { x: 0.6, y: 0.1, w: 0.2, h: 0.2 } },
  { id: 'd3', label: 'tomato', confidence: 0.81, box: { x: 0.6, y: 0.5, w: 0.2, h: 0.2 } },
]

const item = (id, name, count, detectionIds) => ({
  id,
  name,
  storage: 'pantry',
  bestBefore: isoDate(addDays(7)),
  source: 'detector',
  confidence: 0.9,
  count,
  detectionIds,
})

/** What POST /hauls sends back for `found`. */
const apiHaul = {
  items: [item('l1', 'Bananas', 1, ['d1']), item('l2', 'Tomatoes', 2, ['d2', 'd3'])],
}

function stubApi({ failLookup = false } = {}) {
  const fetchMock = vi.fn(async (url, options) => {
    if (url.endsWith('/hauls')) {
      return failLookup ? new Response('{}', { status: 500 }) : Response.json(apiHaul)
    }
    if (url.endsWith('/pantry/bulk')) {
      const body = JSON.parse(options.body)
      return Response.json(
        body.map((b, i) => ({ ...b, id: `saved-${i}`, freezerDays: null, thawed: false })),
        { status: 201 },
      )
    }
    if (url.endsWith('/pantry')) return Response.json([])
    return Response.json({})
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const bodyOf = (fetchMock, path) => {
  const call = fetchMock.mock.calls.find(([url]) => url.endsWith(path))
  return call && JSON.parse(call[1].body)
}

async function openScreen() {
  const router = createMemoryRouter(routes, { initialEntries: ['/app/scan/loose'] })
  render(<RouterProvider router={router} />)
  await screen.findByRole('heading', { name: 'Add loose items' })
  return router
}

/** No live camera (like jsdom): pick a photo through the file input. */
async function uploadPhoto(user) {
  const router = await openScreen()
  const photo = new File(['haul'], 'haul.jpg', { type: 'image/jpeg' })
  await user.upload(document.querySelectorAll('input[type=file]')[1], photo)
  return router
}

beforeEach(() => {
  // jsdom has no object URLs.
  URL.createObjectURL = vi.fn(() => 'blob:haul')
  URL.revokeObjectURL = vi.fn()
  detector.detectFile.mockImplementation(async (file) => ({ photo: file, detections: found }))
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  clearPantryCache()
})

describe('Add loose items', () => {
  it('shows the photo, its boxes and one row per food', async () => {
    const fetchMock = stubApi()
    await uploadPhoto(userEvent.setup())

    expect(await screen.findByText('Found 2 items without a UPC')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Your haul photo' })).toHaveAttribute('src', 'blob:haul')
    expect(screen.getByText('banana 0.94')).toBeInTheDocument()
    expect(screen.getByText('Tomatoes × 2')).toBeInTheDocument()
    // Only labels go to the API, never the photo or its boxes.
    expect(bodyOf(fetchMock, '/hauls')).toEqual({
      detections: found.map(({ id, label, confidence }) => ({ id, label, confidence })),
    })
  })

  it('saves the items it keeps as detector items and opens the pantry', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    const router = await uploadPhoto(user)

    await user.click(await screen.findByRole('button', { name: /Bananas/ }))
    await user.click(screen.getByRole('button', { name: 'Add 1 item to pantry' }))

    expect(await screen.findByRole('heading', { name: 'Pantry' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app/pantry')
    expect(bodyOf(fetchMock, '/pantry/bulk')).toEqual([
      {
        name: 'Tomatoes',
        storage: 'pantry',
        bestBefore: isoDate(addDays(7)),
        source: 'detector',
        purchasedOn: TODAY,
        note: '2 from haul photo',
      },
    ])
  })

  it('says so when nothing was found, without calling the API', async () => {
    detector.detectFile.mockImplementation(async (file) => ({ photo: file, detections: [] }))
    const fetchMock = stubApi()
    await uploadPhoto(userEvent.setup())

    expect(await screen.findByText(/didn't spot any loose items/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add 0 items to pantry' })).toBeDisabled()
    expect(bodyOf(fetchMock, '/hauls')).toBeUndefined()
  })

  it('says when the backup detector found the food', async () => {
    stubApi()
    detector.detectFile.mockImplementation(async (file) => ({
      photo: file,
      detections: found,
      model: 'backup',
    }))
    await uploadPhoto(userEvent.setup())

    expect(await screen.findByRole('note')).toHaveTextContent('Found with the backup detector')
  })

  it('has no backup note when the main detector found the food', async () => {
    stubApi()
    await uploadPhoto(userEvent.setup())

    await screen.findByText('Found 2 items without a UPC')
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
  })

  it('explains when the detector model is not set up', async () => {
    detector.detectFile.mockImplementation(async (file) => ({
      photo: file,
      detections: [],
      error: new detector.DetectorUnavailable('no model'),
    }))
    stubApi()
    await uploadPhoto(userEvent.setup())

    expect(await screen.findByRole('alert')).toHaveTextContent("detector isn't set up")
    expect(screen.getByRole('button', { name: 'Add 0 items to pantry' })).toBeDisabled()
  })

  it('offers Try again when the best-before lookup fails', async () => {
    const user = userEvent.setup()
    stubApi({ failLookup: true })
    await uploadPhoto(user)

    expect(await screen.findByRole('alert')).toHaveTextContent("couldn't look up best-before")
    stubApi()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Found 2 items without a UPC')).toBeInTheDocument()
  })

  describe('with a live camera', () => {
    let stopTrack

    beforeEach(() => {
      stopTrack = vi.fn()
      const stream = { getTracks: () => [{ stop: stopTrack }] }
      vi.stubGlobal('navigator', {
        ...navigator,
        mediaDevices: { getUserMedia: vi.fn(async () => stream) },
      })
      vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
      detector.captureFrame.mockImplementation(async () => ({
        photo: new Blob(['frame']),
        detections: found,
      }))
    })

    it('freezes the frame with its detections when the shutter is pressed', async () => {
      const user = userEvent.setup()
      stubApi()
      await openScreen()

      const shutter = screen.getByRole('button', { name: 'Take photo' })
      await waitFor(() => expect(shutter).toBeEnabled())
      await user.click(shutter)

      expect(await screen.findByText('Found 2 items without a UPC')).toBeInTheDocument()
      expect(detector.captureFrame).toHaveBeenCalledWith(expect.any(HTMLVideoElement))
      expect(screen.queryByLabelText('Live camera')).not.toBeInTheDocument()
      expect(stopTrack).toHaveBeenCalled() // the camera is let go once the photo is taken
    })

    it('falls back to photos when camera access is blocked', async () => {
      const denied = Object.assign(new Error('denied'), { name: 'NotAllowedError' })
      navigator.mediaDevices.getUserMedia.mockRejectedValue(denied)
      stubApi()
      await openScreen()

      expect(await screen.findByRole('alert')).toHaveTextContent('Camera access is blocked')
      expect(screen.getByRole('button', { name: 'Take photo' })).toBeEnabled()
      expect(screen.getByRole('button', { name: 'Upload a photo' })).toBeEnabled()
    })
  })
})
