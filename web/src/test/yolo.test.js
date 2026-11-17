import { describe, expect, it } from 'vitest'
import { decode, letterbox, toInput } from '../lib/yolo'

const LABELS = ['apple', 'banana']

/** A fake YOLO26 [1, rows, 6] output from rows of [x1, y1, x2, y2, score, class]. */
function output(rows) {
  return { data: new Float32Array(rows.flat()), dims: [1, rows.length, rows[0].length] }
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

  it('maps boxes back onto the photo as fractions', () => {
    // A banana in the middle of the photo: corners (160, 230) to (480, 410) in input pixels,
    // which is 640×360 photo pixels starting at (320, 180).
    const { data, dims } = output([[160, 230, 480, 410, 0.9, 1]])
    const [banana] = decode(data, dims, LABELS, fit, 1280, 720, 0.35)
    expect(banana.label).toBe('banana')
    expect(banana.confidence).toBe(0.9)
    expect(banana.box.x).toBeCloseTo(0.25)
    expect(banana.box.y).toBeCloseTo(0.25)
    expect(banana.box.w).toBeCloseTo(0.5)
    expect(banana.box.h).toBeCloseTo(0.5)
  })

  it('keeps every box above the threshold, most confident first, and skips empty rows', () => {
    const { data, dims } = output([
      [10, 150, 100, 250, 0.6, 0],
      [0, 0, 0, 0, 0, 0], // an unused row
      [200, 150, 300, 250, 0.8, 0],
      [400, 150, 500, 250, 0.2, 1], // below the threshold
    ])
    const found = decode(data, dims, LABELS, fit, 1280, 720, 0.35)
    expect(found.map((d) => `${d.label} ${d.confidence}`)).toEqual(['apple 0.8', 'apple 0.6'])
  })

  it('skips a class the labels file does not have', () => {
    const { data, dims } = output([[160, 230, 480, 410, 0.9, 7]])
    expect(decode(data, dims, LABELS, fit, 1280, 720, 0.35)).toEqual([])
  })

  it('refuses an output that is not YOLO26 end-to-end (like YOLO11)', () => {
    const yolo11 = { data: new Float32Array(6 * 8400), dims: [1, 6, 8400] }
    expect(() => decode(yolo11.data, yolo11.dims, LABELS, fit, 1280, 720, 0.35)).toThrow(
      /Export a YOLO26 model/,
    )
  })
})
