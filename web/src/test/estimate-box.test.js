import { describe, expect, it } from 'vitest'
import { estimateBox, hintAt, regionAt } from '../lib/estimateBox'

/** A width × height grey picture with a coloured rectangle on it (pixel coordinates). */
function picture(width, height, rect, colour = [230, 200, 30]) {
  const data = new Uint8ClampedArray(width * height * 4)
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const inside = x >= rect.x && x < rect.x + rect.w && y >= rect.y && y < rect.y + rect.h
      const [r, g, b] = inside ? colour : [120, 120, 120]
      data.set([r, g, b, 255], (y * width + x) * 4)
    }
  }
  return { data, width, height }
}

const lemon = { x: 40, y: 20, w: 20, h: 16 } // in a 100 × 80 picture

describe('regionAt', () => {
  it('boxes the patch of colour around the tap', () => {
    const box = regionAt(picture(100, 80, lemon), { x: 0.5, y: 0.35 })
    expect(box.x).toBeCloseTo(0.39)
    expect(box.y).toBeCloseTo(0.24)
    expect(box.w).toBeCloseTo(0.22)
    expect(box.h).toBeCloseTo(0.22)
  })

  it('gives up when the tap is on the background', () => {
    expect(regionAt(picture(100, 80, lemon), { x: 0.05, y: 0.05 })).toBeNull()
  })

  it('gives up on a speck', () => {
    const speck = picture(100, 80, { x: 50, y: 40, w: 1, h: 1 })
    expect(regionAt(speck, { x: 0.505, y: 0.505 })).toBeNull()
  })
})

describe('hintAt', () => {
  const hint = (label, confidence, box, alternatives = []) => ({
    label,
    confidence,
    box,
    alternatives,
  })
  const spot = { x: 0.4, y: 0.4, w: 0.2, h: 0.2 }

  it('takes the most confident weak find under the tap, with its names', () => {
    const found = hintAt(
      [hint('lime', 0.1, spot, ['grape']), hint('lemon', 0.2, { ...spot, x: 0.41 })],
      { x: 0.5, y: 0.5 },
    )
    expect(found.box.x).toBe(0.41)
    expect(found.labels).toEqual(['lemon', 'lime', 'grape'])
  })

  it('ignores finds away from the tap or already boxed', () => {
    expect(hintAt([hint('lemon', 0.2, spot)], { x: 0.1, y: 0.1 })).toBeNull()
    expect(hintAt([hint('lemon', 0.2, spot)], { x: 0.5, y: 0.5 }, [spot])).toBeNull()
  })
})

describe('estimateBox', () => {
  it('prefers the detector, then the colour, then nothing', () => {
    const pixels = picture(100, 80, lemon)
    const tap = { x: 0.5, y: 0.35 }
    const hints = [{ label: 'lemon', confidence: 0.2, box: { x: 0.3, y: 0.2, w: 0.4, h: 0.4 } }]

    expect(estimateBox({ point: tap, hints, pixels, existing: [] }).from).toBe('detector')
    expect(estimateBox({ point: tap, hints: [], pixels, existing: [] }).from).toBe('colour')
    expect(estimateBox({ point: { x: 0.05, y: 0.05 }, hints: [], pixels, existing: [] })).toBeNull()
    expect(estimateBox({ point: tap, hints: [], pixels: null, existing: [] })).toBeNull()
  })
})
