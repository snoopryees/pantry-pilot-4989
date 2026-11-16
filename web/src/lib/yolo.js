// The maths around a YOLO (v8/11) ONNX model: fitting a photo into its square input, and turning
// its raw output into boxes. No ONNX Runtime here, so it's easy to test.

export const INPUT_SIZE = 640
export const PAD_GREY = 114 / 255 // what Ultralytics fills the letterbox bars with
const IOU_THRESHOLD = 0.45

/**
 * Scale a srcW×srcH photo to fit the square input without stretching, centred, with grey bars.
 * @returns {{ scale: number, padX: number, padY: number, w: number, h: number }}
 */
export function letterbox(srcW, srcH, size = INPUT_SIZE) {
  const scale = Math.min(size / srcW, size / srcH)
  const w = Math.round(srcW * scale)
  const h = Math.round(srcH * scale)
  return { scale, padX: Math.floor((size - w) / 2), padY: Math.floor((size - h) / 2), w, h }
}

/**
 * RGBA pixels (from a canvas) -> the model's input: planar RGB floats from 0 to 1.
 * @param {Uint8ClampedArray} rgba size×size×4
 */
export function toInput(rgba, size = INPUT_SIZE) {
  const area = size * size
  const input = new Float32Array(3 * area)
  for (let p = 0; p < area; p++) {
    input[p] = rgba[p * 4] / 255
    input[area + p] = rgba[p * 4 + 1] / 255
    input[2 * area + p] = rgba[p * 4 + 2] / 255
  }
  return input
}

const clamp01 = (v) => Math.min(Math.max(v, 0), 1)

/**
 * Raw output -> boxes on the original photo, as fractions of its width and height.
 * YOLO11's output is [1, 4 + classes, anchors]: centre x, centre y, width, height (input pixels),
 * then one score per class. There's no separate objectness score.
 *
 * @param {Float32Array} data
 * @param {number[]} dims
 * @param {string[]} labels class names, by index
 * @param {ReturnType<typeof letterbox>} fit
 * @returns {{ label: string, confidence: number, box: { x: number, y: number, w: number, h: number } }[]}
 */
export function decode(data, dims, labels, fit, srcW, srcH, minConfidence) {
  const [, channels, anchors] = dims
  if (dims.length !== 3 || channels !== 4 + labels.length) {
    throw new Error(`Unexpected model output ${JSON.stringify(dims)} for ${labels.length} labels`)
  }
  const found = []
  for (let i = 0; i < anchors; i++) {
    let best = -1
    let bestScore = minConfidence
    for (let c = 4; c < channels; c++) {
      const score = data[c * anchors + i]
      if (score > bestScore) {
        bestScore = score
        best = c - 4
      }
    }
    if (best < 0) continue

    const cx = data[i]
    const cy = data[anchors + i]
    const w = data[2 * anchors + i]
    const h = data[3 * anchors + i]
    // Undo the letterbox, then make it a fraction of the photo.
    const x1 = clamp01((cx - w / 2 - fit.padX) / fit.scale / srcW)
    const y1 = clamp01((cy - h / 2 - fit.padY) / fit.scale / srcH)
    const x2 = clamp01((cx + w / 2 - fit.padX) / fit.scale / srcW)
    const y2 = clamp01((cy + h / 2 - fit.padY) / fit.scale / srcH)
    if (x2 <= x1 || y2 <= y1) continue
    found.push({
      label: labels[best],
      confidence: Math.round(bestScore * 1000) / 1000,
      box: { x: x1, y: y1, w: x2 - x1, h: y2 - y1 },
    })
  }
  return nms(found)
}

function iou(a, b) {
  const x1 = Math.max(a.x, b.x)
  const y1 = Math.max(a.y, b.y)
  const x2 = Math.min(a.x + a.w, b.x + b.w)
  const y2 = Math.min(a.y + a.h, b.y + b.h)
  const overlap = Math.max(0, x2 - x1) * Math.max(0, y2 - y1)
  const union = a.w * a.h + b.w * b.h - overlap
  return union > 0 ? overlap / union : 0
}

/** Keep the most confident box where boxes of the same label overlap a lot. */
export function nms(found, threshold = IOU_THRESHOLD) {
  const kept = []
  for (const d of [...found].sort((a, b) => b.confidence - a.confidence)) {
    if (!kept.some((k) => k.label === d.label && iou(k.box, d.box) > threshold)) kept.push(d)
  }
  return kept
}
