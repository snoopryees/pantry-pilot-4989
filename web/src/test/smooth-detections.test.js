import { describe, expect, it } from 'vitest'
import { HOLD_FRAMES, smoothDetections } from '../lib/smoothDetections'

const found = (label, x, confidence = 0.8) => ({
  label,
  confidence,
  alternatives: [],
  box: { x, y: 0.2, w: 0.2, h: 0.2 },
})

describe('smoothDetections', () => {
  it('shows new foods as they are', () => {
    const shown = smoothDetections([], [found('banana', 0.1)])
    expect(shown).toEqual([{ ...found('banana', 0.1), missed: 0 }])
  })

  it('moves a box part of the way towards where it was found again', () => {
    const first = smoothDetections([], [found('banana', 0.1)])
    const [next] = smoothDetections(first, [found('banana', 0.2)])
    expect(next.box.x).toBeGreaterThan(0.1)
    expect(next.box.x).toBeLessThan(0.2)
    expect(next.missed).toBe(0)
  })

  it(`keeps showing a food missed for up to ${HOLD_FRAMES} frames, then drops it`, () => {
    let shown = smoothDetections([], [found('banana', 0.1)])
    for (let frame = 1; frame <= HOLD_FRAMES; frame++) {
      shown = smoothDetections(shown, [])
      expect(shown.map((d) => [d.label, d.missed])).toEqual([['banana', frame]])
    }
    expect(smoothDetections(shown, [])).toEqual([])
  })

  it('does not match a box to a different food in the same place', () => {
    const shown = smoothDetections([], [found('banana', 0.1)])
    const next = smoothDetections(shown, [found('lemon', 0.1)])
    expect(next.map((d) => [d.label, d.missed])).toEqual([
      ['lemon', 0],
      ['banana', 1],
    ])
  })

  it('matches each food once, to the closest box', () => {
    const shown = smoothDetections([], [found('tomato', 0.1), found('tomato', 0.6)])
    const next = smoothDetections(shown, [found('tomato', 0.12), found('tomato', 0.62)])
    expect(next.map((d) => d.missed)).toEqual([0, 0])
    expect(next.map((d) => Math.round(d.box.x * 100))).toEqual([11, 61])
  })
})
