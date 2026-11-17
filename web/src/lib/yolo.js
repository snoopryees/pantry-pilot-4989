// The maths around a YOLO26 ONNX model: fitting a photo into its square input, and turning its
// output into boxes. No ONNX Runtime here, so it's easy to test.

export const INPUT_SIZE = 640
export const PAD_GREY = 114 / 255 // what Ultralytics fills the letterbox bars with
const FIELDS = 6 // x1, y1, x2, y2, score, class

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
 * Model output -> boxes on the original photo, as fractions of its width and height.
 *
 * YOLO26 exported end-to-end (export_web.py passes nms=False) gives [1, 300, 6]: up to 300 final
 * boxes, one per object, so there's no NMS clean-up to do here. Each row is x1, y1, x2, y2 (input
 * pixels), score, class index. Rows with nothing in them have a score near 0.
 *
 * @param {Float32Array} data
 * @param {number[]} dims
 * @param {string[]} labels class names, by index
 * @param {ReturnType<typeof letterbox>} fit
 * @returns {{ label: string, confidence: number, box: { x: number, y: number, w: number, h: number } }[]}
 */
export function decode(data, dims, labels, fit, srcW, srcH, minConfidence) {
  const [, rows, fields] = dims
  if (dims.length !== 3 || fields !== FIELDS) {
    throw new Error(
      `Unexpected model output ${JSON.stringify(dims)}. Export a YOLO26 model with ` +
        'ml/grocery_detector/export_web.py',
    )
  }
  // Undo the letterbox, then make it a fraction of the photo.
  const toX = (v) => clamp01((v - fit.padX) / fit.scale / srcW)
  const toY = (v) => clamp01((v - fit.padY) / fit.scale / srcH)

  const found = []
  for (let r = 0; r < rows; r++) {
    const row = r * FIELDS
    const score = data[row + 4]
    const label = labels[Math.round(data[row + 5])]
    if (score < minConfidence || !label) continue

    const x1 = toX(data[row])
    const y1 = toY(data[row + 1])
    const x2 = toX(data[row + 2])
    const y2 = toY(data[row + 3])
    if (x2 <= x1 || y2 <= y1) continue
    found.push({
      label,
      confidence: Math.round(score * 1000) / 1000,
      box: { x: x1, y: y1, w: x2 - x1, h: y2 - y1 },
    })
  }
  return found.sort((a, b) => b.confidence - a.confidence)
}
