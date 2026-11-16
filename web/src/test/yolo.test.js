import { describe, expect, it } from 'vitest'
import { decode, letterbox, nms, toInput } from '../lib/yolo'

const LABELS = ['apple', 'banana']

/** A fake [1, 4 + classes, anchors] output from rows of [cx, cy, w, h, ...scores]. */
function output(rows) {
  const channels = rows[0].length
  const data = new Float32Array(channels * rows.length)
  rows.forEach((row, i) => row.forEach((v, c) => (data[c * rows.length + i] = v)))
  return { data, dims: [1, channels, rows.length] }
}

describe('letterbox', () => {
  it('fits a landscape photo across the width, centred with bars above and below', () => {
    expect(letterbox(1280, 720)).toEqual({ scale: 0.5, padX: 0, padY: 140, w: 640, h: 360 })
  })

  it('fits a portrait photo down the height', () => {
    expect(letterbox(720, 1280)).toEqual({ scale: 0.5, padX: 140, padY: 0, w: 360, h: 640 })
  })
})

describe('toInput', () => {
  it('splits RGBA pixels into red, green and blue planes from 0 to 1', () => {
    const rgba = new Uint8ClampedArray([
      255, 0, 51, 255, 0, 255, 102, 255, 0, 0, 0, 255, 0, 0, 0, 0,
    ])
    expect(Array.from(toInput(rgba, 2)).map((v) => Math.round(v * 10) / 10)).toEqual([
      1, 0, 0, 0, 0, 1, 0, 0, 0.2, 0.4, 0, 0,
    ])
  })
})

describe('decode', () => {
  const fit = letterbox(1280, 720) // scale 0.5, 140px bars top and bottom

  it('maps boxes back onto the photo as fractions, best class only', () => {
    // A banana in the middle of the photo: 320×180 input pixels = 640×360 photo pixels.
    const { data, dims } = output([[320, 320, 320, 180, 0.1, 0.9]])
    const [banana] = decode(data, dims, LABELS, fit, 1280, 720, 0.35)
    expect(banana.label).toBe('banana')
    expect(banana.confidence).toBe(0.9)
    expect(banana.box.x).toBeCloseTo(0.25)
    expect(banana.box.y).toBeCloseTo(0.25)
    expect(banana.box.w).toBeCloseTo(0.5)
    expect(banana.box.h).toBeCloseTo(0.5)
  })

  it('drops anything below the confidence threshold', () => {
    const { data, dims } = output([[320, 320, 100, 100, 0.2, 0.3]])
    expect(decode(data, dims, LABELS, fit, 1280, 720, 0.35)).toEqual([])
  })

  it('refuses an output that does not match the labels', () => {
    const { data, dims } = output([[320, 320, 100, 100, 0.9]])
    expect(() => decode(data, dims, LABELS, fit, 1280, 720, 0.35)).toThrow(/Unexpected model/)
  })
})

describe('nms', () => {
  const box = (x, y) => ({ x, y, w: 0.2, h: 0.2 })

  it('keeps only the most confident of heavily overlapping boxes with the same label', () => {
    const kept = nms([
      { label: 'apple', confidence: 0.6, box: box(0.1, 0.1) },
      { label: 'apple', confidence: 0.9, box: box(0.11, 0.11) },
      { label: 'apple', confidence: 0.7, box: box(0.6, 0.6) },
      { label: 'banana', confidence: 0.5, box: box(0.1, 0.1) },
    ])
    expect(kept.map((d) => `${d.label} ${d.confidence}`)).toEqual([
      'apple 0.9',
      'apple 0.7',
      'banana 0.5',
    ])
  })
})
