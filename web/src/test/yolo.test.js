import { describe, expect, it } from 'vitest'
import { decode, letterbox, nms, oneLabelPerBox, toInput } from '../lib/yolo'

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

  it('ignores the mask numbers a segmentation model adds after each row', () => {
    const row = [160, 230, 480, 410, 0.9, 1, ...Array(32).fill(0.5)]
    const { data, dims } = output([row])
    expect(dims).toEqual([1, 1, 38])
    expect(decode(data, dims, LABELS, fit, 1280, 720, 0.35).map((d) => d.label)).toEqual(['banana'])
  })

  it('refuses an output it does not know', () => {
    const odd = { data: new Float32Array(15), dims: [1, 3, 5] } // too few for either layout
    expect(() => decode(odd.data, odd.dims, LABELS, fit, 1280, 720, 0.35)).toThrow(
      /Unexpected model output/,
    )
  })
})

/**
 * A fake raw output (older YOLOs such as YOLO11): [1, 4 + classes + extra, anchors], one column per
 * candidate. Each candidate is [cx, cy, w, h, ...class scores].
 */
function rawOutput(candidates, extra = 0) {
  const channels = candidates[0].length + extra
  const anchors = candidates.length
  const data = new Float32Array(channels * anchors)
  candidates.forEach((values, a) => values.forEach((v, c) => (data[c * anchors + a] = v)))
  return { data, dims: [1, channels, anchors] }
}

describe('decode, raw output with NMS', () => {
  const fit = letterbox(640, 640) // no scaling, no bars
  // Lots of empty anchors, so it looks like a real raw output (anchors > channels).
  const empty = Array.from({ length: 60 }, () => [0, 0, 0, 0, 0, 0])

  it('turns centre boxes into corners and keeps the best class of each candidate', () => {
    const { data, dims } = rawOutput([[320, 320, 64, 128, 0.2, 0.9], ...empty])
    const [found] = decode(data, dims, LABELS, fit, 640, 640, 0.35)
    expect(found.label).toBe('banana')
    expect(found.confidence).toBe(0.9)
    expect(found.box.x).toBeCloseTo(0.45)
    expect(found.box.y).toBeCloseTo(0.4)
    expect(found.box.w).toBeCloseTo(0.1)
    expect(found.box.h).toBeCloseTo(0.2)
  })

  it('keeps one box per object: overlapping boxes of the same food are merged', () => {
    const { data, dims } = rawOutput([
      [100, 100, 80, 80, 0.7, 0],
      [104, 102, 80, 80, 0.9, 0], // same apple, more confident
      [400, 400, 80, 80, 0.8, 0], // another apple
      [140, 100, 80, 80, 0, 0.6], // a banana partly over the apple is a different thing
      ...empty,
    ])
    const found = decode(data, dims, LABELS, fit, 640, 640, 0.35)
    expect(found.map((d) => `${d.label} ${d.confidence}`)).toEqual([
      'apple 0.9',
      'apple 0.8',
      'banana 0.6',
    ])
  })

  it('offers the runner-up classes as alternatives', () => {
    const { data, dims } = rawOutput([[320, 320, 64, 64, 0.2, 0.9], ...empty])
    const [found] = decode(data, dims, LABELS, fit, 640, 640, 0.35)
    expect(found.alternatives).toEqual(['apple'])
  })

  it('ignores mask numbers after the class scores', () => {
    const { data, dims } = rawOutput([[320, 320, 64, 64, 0.9, 0], ...empty], 32)
    expect(dims[1]).toBe(4 + LABELS.length + 32)
    expect(decode(data, dims, LABELS, fit, 640, 640, 0.35).map((d) => d.label)).toEqual(['apple'])
  })
})

describe('nms', () => {
  it('keeps the most confident of overlapping boxes', () => {
    const box = (score, x) => ({ label: 'apple', score, x1: x, y1: 0, x2: x + 10, y2: 10 })
    expect(nms([box(0.5, 0), box(0.9, 1), box(0.7, 50)]).map((b) => b.score)).toEqual([0.9, 0.7])
  })
})

describe('oneLabelPerBox', () => {
  const box = (label, score, x) => ({ label, score, x1: x, y1: 0, x2: x + 100, y2: 100 })

  it('keeps the most confident name when one object gets several', () => {
    const kept = oneLabelPerBox([
      box('papaya', 0.5, 0),
      box('pumpkin', 0.64, 1),
      box('apple', 0.9, 300),
    ])
    expect(kept.map((b) => b.label)).toEqual(['apple', 'pumpkin'])
  })

  it('offers the names that lost as alternatives', () => {
    const [kept] = oneLabelPerBox([box('papaya', 0.5, 0), box('pumpkin', 0.64, 1)])
    expect(kept.alternatives).toEqual(['papaya'])
  })

  it('keeps different foods that only partly overlap', () => {
    const kept = oneLabelPerBox([box('onion', 0.8, 0), box('potato', 0.7, 40)])
    expect(kept.map((b) => b.label)).toEqual(['onion', 'potato'])
  })
})

describe('decode keeps one name per object', () => {
  it('drops a second food name on the same box (end-to-end output)', () => {
    const fit = letterbox(640, 640)
    const data = new Float32Array([100, 100, 200, 200, 0.7, 0, 100, 100, 200, 200, 0.6, 1])
    const found = decode(data, [1, 2, 6], LABELS, fit, 640, 640, 0.35)
    expect(found.map((d) => d.label)).toEqual(['apple'])
    expect(found[0].alternatives).toEqual(['banana'])
  })
})
