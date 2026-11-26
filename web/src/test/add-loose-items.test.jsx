import { render, screen, waitFor, within } from '@testing-library/react'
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

/** What Gemini finds when the detector found nothing (POST /hauls/identify). */
const geminiFound = [
  { id: 'g1', label: 'banana', confidence: 0.5, box: { x: 0.1, y: 0.2, w: 0.3, h: 0.4 } },
]

function stubApi({ failLookup = false, share = false, gemini = [] } = {}) {
  const fetchMock = vi.fn(async (url, options) => {
    if (url.endsWith('/hauls/identify')) {
      return gemini ? Response.json({ detections: gemini }) : new Response('{}', { status: 503 })
    }
    if (url.endsWith('/training/settings')) return Response.json({ share, photoCount: 0 })
    if (url.endsWith('/training/photos')) return Response.json({ id: 'p1' }, { status: 201 })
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

/** The last request to `path`'s JSON body: fixing a name looks the foods up again. */
const lastBodyOf = (fetchMock, path) => {
  const call = fetchMock.mock.calls.findLast(([url]) => url.endsWith(path))
  return call && JSON.parse(call[1].body)
}

const labelsSent = (fetchMock) => lastBodyOf(fetchMock, '/hauls').detections.map((d) => d.label)

/** The training photo upload's form, or undefined when none was sent. */
const trainingForm = (fetchMock) =>
  fetchMock.mock.calls.find(([url]) => url.endsWith('/training/photos'))?.[1].body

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
        quantity: 2,
        unit: 'count',
      },
    ])
  })

  it('detector results never go to Gemini', async () => {
    const fetchMock = stubApi()
    await uploadPhoto(userEvent.setup())

    expect(await screen.findByText('Found 2 items without a UPC')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith('/hauls/identify'))).toBe(false)
  })

  describe('when the detector finds nothing', () => {
    beforeEach(() => {
      detector.detectFile.mockImplementation(async (file) => ({ photo: file, detections: [] }))
    })

    it('asks Gemini and shows what it found to check', async () => {
      const fetchMock = stubApi({ gemini: geminiFound })
      await uploadPhoto(userEvent.setup())

      expect(await screen.findByText('Found 2 items without a UPC')).toBeInTheDocument()
      expect(screen.getByText(/Gemini suggested these/)).toBeInTheDocument()
      const call = fetchMock.mock.calls.find(([url]) => url.endsWith('/hauls/identify'))
      expect(call[1].body.get('image')).toBeInstanceOf(File)
      // Gemini's boxes are looked up like the detector's, and named without a score.
      expect(labelsSent(fetchMock)).toEqual(['banana'])
      expect(screen.queryByText('banana 0.50')).not.toBeInTheDocument()
    })

    it('shares what Gemini found for training, as foods the detector missed', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi({ share: true, gemini: geminiFound })
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')

      await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))

      await screen.findByRole('heading', { name: 'Pantry' })
      await waitFor(() => expect(trainingForm(fetchMock)).toBeDefined())
      const form = trainingForm(fetchMock)
      expect(JSON.parse(form.get('labels'))).toEqual([
        { label: 'banana', x: 0.1, y: 0.2, w: expect.closeTo(0.3), h: expect.closeTo(0.4) },
      ])
      // The detector's own list is empty: these are exactly the photos it needs to learn from.
      expect(JSON.parse(form.get('detected'))).toEqual([])
    })

    it('says so when Gemini finds nothing either', async () => {
      const fetchMock = stubApi({ gemini: [] })
      await uploadPhoto(userEvent.setup())

      expect(await screen.findByText(/didn't spot any loose items/)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Add 0 items to pantry' })).toBeDisabled()
      expect(bodyOf(fetchMock, '/hauls')).toBeUndefined()
    })

    it('says so when Gemini is not available', async () => {
      stubApi({ gemini: null })
      await uploadPhoto(userEvent.setup())

      expect(await screen.findByText(/didn't spot any loose items/)).toBeInTheDocument()
      expect(screen.queryByText(/Gemini suggested/)).not.toBeInTheDocument()
    })

    it('asks Gemini when the detector is not set up, and explains if that fails too', async () => {
      detector.detectFile.mockImplementation(async (file) => ({
        photo: file,
        detections: [],
        error: new detector.DetectorUnavailable('no model'),
      }))
      stubApi({ gemini: null })
      await uploadPhoto(userEvent.setup())

      expect(await screen.findByRole('alert')).toHaveTextContent("detector isn't set up")
      expect(screen.getByRole('button', { name: 'Add 0 items to pantry' })).toBeDisabled()
    })

    it('uses what Gemini found when the detector is not set up', async () => {
      detector.detectFile.mockImplementation(async (file) => ({
        photo: file,
        detections: [],
        error: new detector.DetectorUnavailable('no model'),
      }))
      stubApi({ gemini: geminiFound })
      await uploadPhoto(userEvent.setup())

      expect(await screen.findByText('Found 2 items without a UPC')).toBeInTheDocument()
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })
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

  describe('fixing what the detector found', () => {
    beforeEach(() => {
      // jsdom lays nothing out, so give the photo a size to tap on.
      vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
        left: 0,
        top: 0,
        width: 400,
        height: 300,
        right: 400,
        bottom: 300,
        x: 0,
        y: 0,
      })
    })

    it('renames a box from the most likely foods and looks the foods up again', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi()
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')

      await user.click(screen.getByRole('button', { name: /^Banana\. Tap to change/ }))
      const sheet = screen.getByRole('dialog', { name: 'What is this?' })
      expect(sheet).toHaveTextContent('The detector said Banana.')
      await user.click(within(sheet).getByRole('button', { name: 'Mango' }))

      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      expect(screen.getByText('Mango')).toBeInTheDocument() // the box's new caption
      await waitFor(() => expect(labelsSent(fetchMock)).toEqual(['mango', 'tomato', 'tomato']))
    })

    it('offers every other food in a dropdown', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi()
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')

      await user.click(screen.getByRole('button', { name: /^Banana\. Tap to change/ }))
      await user.selectOptions(screen.getByRole('combobox', { name: 'Something else' }), 'garlic')

      await waitFor(() => expect(labelsSent(fetchMock)).toContain('garlic'))
    })

    it('removes a box that is not a food on the list', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi()
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')

      await user.click(screen.getByRole('button', { name: /^Banana\. Tap to change/ }))
      await user.click(screen.getByRole('button', { name: 'Wrong: not a food on the list' }))

      expect(screen.queryByText('banana 0.94')).not.toBeInTheDocument()
      await waitFor(() => expect(labelsSent(fetchMock)).toEqual(['tomato', 'tomato']))
    })

    it('draws a box where a food was missed and names it', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi()
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')

      await user.click(screen.getByRole('img', { name: 'Your haul photo' }))
      expect(screen.getByRole('button', { name: /^New box/ })).toBeInTheDocument()
      expect(screen.getByText(/Drag the box or its corners/)).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Choose food' }))
      await user.selectOptions(screen.getByRole('combobox', { name: 'Food' }), 'lemon')

      await waitFor(() => expect(labelsSent(fetchMock)).toContain('lemon'))
      expect(screen.getByRole('button', { name: /^Lemon\. Tap to change/ })).toBeInTheDocument()
    })

    it("sizes a tapped box from the detector's weaker guesses and offers their names", async () => {
      const user = userEvent.setup()
      const hint = { x: 0, y: 0, w: 0.25, h: 0.3 } // the tap lands at the photo's corner
      detector.detectFile.mockImplementation(async (file) => ({
        photo: file,
        detections: found,
        hints: [{ label: 'lemon', confidence: 0.2, alternatives: ['lime'], box: hint }],
      }))
      stubApi()
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')

      await user.click(screen.getByRole('img', { name: 'Your haul photo' }))
      const drawn = screen.getByRole('button', { name: /^New box/ })
      expect(drawn.style.width).toBe('25%')
      expect(drawn.style.height).toBe('30%')
      expect(screen.getByText(/might be Lemon/)).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Choose food' }))
      const likely = screen.getByRole('list', { name: 'Most likely' })
      expect(
        within(likely)
          .getAllByRole('button')
          .map((b) => b.textContent),
      ).toEqual(['Lemon', 'Lime'])
    })

    it('shares the photo with the fixed boxes when the items are added', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi({ share: true })
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')
      expect(screen.getByRole('note')).toHaveTextContent('help train the grocery detector')

      await user.click(screen.getByRole('button', { name: /^Banana\. Tap to change/ }))
      await user.click(screen.getByRole('button', { name: 'Mango' }))
      await waitFor(() => expect(labelsSent(fetchMock)).toContain('mango'))
      await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))

      await screen.findByRole('heading', { name: 'Pantry' })
      await waitFor(() => expect(trainingForm(fetchMock)).toBeDefined())
      const form = trainingForm(fetchMock)
      const labels = JSON.parse(form.get('labels'))
      const detected = JSON.parse(form.get('detected'))
      expect(labels.map((b) => b.label)).toEqual(['mango', 'tomato', 'tomato'])
      expect(detected.map((b) => b.label)).toEqual(['banana', 'tomato', 'tomato'])
      expect(labels[0]).toEqual({
        label: 'mango',
        x: 0.1,
        y: 0.2,
        w: expect.closeTo(0.3),
        h: expect.closeTo(0.4),
      })
      expect(form.get('image')).toBeInstanceOf(Blob)
    })

    it('keeps the photo on the phone when sharing is off', async () => {
      const user = userEvent.setup()
      const fetchMock = stubApi({ share: false })
      await uploadPhoto(user)
      await screen.findByText('Found 2 items without a UPC')
      expect(screen.queryByRole('note')).not.toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Add 2 items to pantry' }))
      await screen.findByRole('heading', { name: 'Pantry' })
      expect(trainingForm(fetchMock)).toBeUndefined()
    })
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

    it('looks for food in the square in the middle of the frame, shown as a guide', async () => {
      vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
      vi.spyOn(HTMLVideoElement.prototype, 'videoWidth', 'get').mockReturnValue(720)
      vi.spyOn(HTMLVideoElement.prototype, 'videoHeight', 'get').mockReturnValue(1280)
      stubApi()
      await openScreen()

      expect(await screen.findByText('Keep the food inside the square')).toBeInTheDocument()
      await waitFor(() =>
        expect(detector.detect).toHaveBeenCalledWith(expect.any(HTMLVideoElement), {
          square: true,
        }),
      )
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
