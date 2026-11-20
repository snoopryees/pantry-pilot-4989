import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import TrainingSetting from '../components/TrainingSetting'
import { moveBox, newBoxAt, resizeBox } from '../lib/boxGeometry'
import { candidates, foodName } from '../lib/foodCandidates'
import { toTrainingBox } from '../lib/trainingPhoto'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('candidates', () => {
  it("puts the model's own guesses first, then foods that look alike", () => {
    const { likely, rest } = candidates('orange', ['mango'])
    expect(likely[0]).toBe('mango')
    expect(likely).toContain('lemon')
    expect(likely).not.toContain('orange')
    expect(rest).not.toContain('orange')
    expect(rest).not.toContain('mango')
  })

  it('offers every food, A to Z, for a box the user drew', () => {
    const { likely, rest } = candidates(null)
    expect(likely).toEqual([])
    expect(rest[0]).toBe('apple')
    expect(rest).toContain('meat_tray')
  })

  it('leaves out names the app does not know', () => {
    expect(candidates('apple', ['dining table']).likely).not.toContain('dining table')
  })

  it('names labels for people', () => {
    expect(foodName('bell_pepper')).toBe('Bell pepper')
  })
})

describe('box geometry', () => {
  const box = { x: 0.1, y: 0.1, w: 0.2, h: 0.2 }

  it('moves a box but keeps it on the photo', () => {
    expect(moveBox(box, 0.1, 0)).toEqual({ ...box, x: 0.2 })
    expect(moveBox(box, 2, 2)).toEqual({ ...box, x: 0.8, y: 0.8 })
  })

  it('resizes from one corner while the opposite one stays', () => {
    const bigger = resizeBox(box, 'se', 0.1, 0.1)
    expect(bigger.x).toBe(0.1)
    expect(bigger.w).toBeCloseTo(0.3)
    const flipped = resizeBox(box, 'nw', 1, 1) // can't cross the other corner
    expect(flipped.w).toBeCloseTo(0.03)
  })

  it('puts a new box centred where the user tapped', () => {
    const made = newBoxAt(0.5, 0.5, 4 / 3)
    expect(made.x + made.w / 2).toBeCloseTo(0.5)
    expect(made.h).toBeCloseTo(0.2 * (4 / 3))
    expect(newBoxAt(0, 0).x).toBe(0) // not off the edge
  })

  it('sends boxes to the API flat, trimmed to the photo', () => {
    expect(toTrainingBox({ label: 'apple', box: { x: -0.1, y: 0.5, w: 0.3, h: 0.7 } })).toEqual({
      label: 'apple',
      x: 0,
      y: 0.5,
      w: expect.closeTo(0.2),
      h: 0.5,
    })
  })
})

describe('Help train the detector', () => {
  function stub(settings) {
    let current = { ...settings }
    const fetchMock = vi.fn(async (url, options = {}) => {
      if (url.endsWith('/training/settings') && options.method === 'PUT') {
        current = { ...current, ...JSON.parse(options.body) }
      }
      if (url.endsWith('/training/photos') && options.method === 'DELETE') {
        current = { ...current, photoCount: 0 }
      }
      return Response.json(current)
    })
    vi.stubGlobal('fetch', fetchMock)
    return fetchMock
  }

  it('is on until turned off', async () => {
    const user = userEvent.setup()
    const fetchMock = stub({ share: true, photoCount: 0 })
    render(<TrainingSetting />)

    const toggle = screen.getByRole('switch', { name: 'Help train the detector' })
    await waitFor(() => expect(toggle).toBeChecked())
    await user.click(toggle)

    await waitFor(() => expect(toggle).not.toBeChecked())
    const put = fetchMock.mock.calls.find(([, options]) => options?.method === 'PUT')
    expect(JSON.parse(put[1].body)).toEqual({ share: false })
  })

  it('deletes the shared photos after asking once more', async () => {
    const user = userEvent.setup()
    const fetchMock = stub({ share: true, photoCount: 3 })
    render(<TrainingSetting />)

    await user.click(await screen.findByRole('button', { name: 'Delete my shared photos' }))
    expect(fetchMock.mock.calls.some(([, o]) => o?.method === 'DELETE')).toBe(false)
    await user.click(screen.getByRole('button', { name: 'Delete all for good' }))

    await waitFor(() => expect(screen.queryByText(/You've shared/)).not.toBeInTheDocument())
    expect(fetchMock.mock.calls.some(([, o]) => o?.method === 'DELETE')).toBe(true)
  })
})
