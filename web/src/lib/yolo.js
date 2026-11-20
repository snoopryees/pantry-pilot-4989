// The maths around a YOLO ONNX model: fitting a photo into its square input, and turning its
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

/** Boxes overlapping more than this are the same object (raw outputs only). */
const NMS_IOU = 0.5
/** At most this many boxes per photo, like YOLO26's end-to-end output. */
const MAX_BOXES = 300

/**
 * Model output -> boxes on the original photo, as fractions of its width and height.
 *
 * Two output layouts are read:
 * - End-to-end, [1, rows, 6+]: YOLO26 exported with export_web.py (nms=False). Up to 300 final
 *   boxes, one per object, so there's no NMS clean-up. Each row
 *   starts x1, y1, x2, y2 (input pixels), score, class index; segmentation models add mask
 *   numbers after those, which are ignored. Rows with nothing in them have a score near 0.
 * - Raw, [1, 4 + classes (+ mask numbers), anchors]: older YOLOs (YOLO11, YOLOv8 and
 *   YOLO-World exports). One column per candidate box (centre x, centre y, width,
 *   height, then a score per class), so overlapping duplicates are removed here (NMS).
 *
 * @param {Float32Array} data
 * @param {number[]} dims
 * @param {string[]} labels class names, by index
 * @param {ReturnType<typeof letterbox>} fit
 * @returns {{ label: string, confidence: number, alternatives: string[], box: { x: number, y: number, w: number, h: number } }[]}
 *   `alternatives` are other foods the model thought the object might be, most likely first, for
 *   the user to pick from when the label is wrong.
 */
export function decode(data, dims, labels, fit, srcW, srcH, minConfidence) {
  // Raw first: [1, 66, 8400] would also pass the end-to-end check.
  const boxes = isRaw(dims, labels)
    ? nms(rawBoxes(data, dims, labels, minConfidence))
    : isEndToEnd(dims)
      ? endToEndBoxes(data, dims, labels, minConfidence)
      : null
  if (!boxes) {
    throw new Error(
      `Unexpected model output ${JSON.stringify(dims)}. Export a model with ` +
        'ml/grocery_detector/export_web.py',
    )
  }

  // Undo the letterbox, then make it a fraction of the photo.
  const toX = (v) => clamp01((v - fit.padX) / fit.scale / srcW)
  const toY = (v) => clamp01((v - fit.padY) / fit.scale / srcH)

  const found = []
  for (const { label, score, alternatives, x1: ax, y1: ay, x2: bx, y2: by } of oneLabelPerBox(
    boxes,
  )) {
    const x1 = toX(ax)
    const y1 = toY(ay)
    const x2 = toX(bx)
    const y2 = toY(by)
    if (x2 <= x1 || y2 <= y1) continue
    found.push({
      label,
      confidence: Math.round(score * 1000) / 1000,
      alternatives: alternatives ?? [],
      box: { x: x1, y: y1, w: x2 - x1, h: y2 - y1 },
    })
  }
  return found.sort((a, b) => b.confidence - a.confidence)
}

/** [1, rows, fields] with at least x1, y1, x2, y2, score, class, and not more rows than boxes. */
const isEndToEnd = (dims) =>
  dims.length === 3 && dims[2] >= FIELDS && dims[1] <= MAX_BOXES && dims[1] > 0

/** [1, 4 + classes (+ extras), anchors], with many more anchors than channels. */
const isRaw = (dims, labels) =>
  dims.length === 3 && dims[1] >= 4 + labels.length && dims[2] > dims[1]

function endToEndBoxes(data, [, rows, fields], labels, minConfidence) {
  const boxes = []
  for (let r = 0; r < rows; r++) {
    const row = r * fields
    const score = data[row + 4]
    const label = labels[Math.round(data[row + 5])]
    if (score < minConfidence || !label) continue
    boxes.push({
      label,
      score,
      x1: data[row],
      y1: data[row + 1],
      x2: data[row + 2],
      y2: data[row + 3],
    })
  }
  return boxes
}

function rawBoxes(data, [, , anchors], labels, minConfidence) {
  const at = (channel, a) => data[channel * anchors + a]
  const boxes = []
  for (let a = 0; a < anchors; a++) {
    let best = -1
    let score = minConfidence
    for (let c = 0; c < labels.length; c++) {
      const s = at(4 + c, a)
      if (s >= score) {
        score = s
        best = c
      }
    }
    if (best < 0) continue
    const alternatives = []
    for (let c = 0; c < labels.length; c++) {
      const s = at(4 + c, a)
      if (c !== best && s >= ALTERNATIVE_MIN) alternatives.push([s, labels[c]])
    }
    const cx = at(0, a)
    const cy = at(1, a)
    const w = at(2, a)
    const h = at(3, a)
    boxes.push({
      label: labels[best],
      score,
      alternatives: alternatives
        .sort((x, y) => y[0] - x[0])
        .slice(0, MAX_ALTERNATIVES)
        .map(([, name]) => name),
      x1: cx - w / 2,
      y1: cy - h / 2,
      x2: cx + w / 2,
      y2: cy + h / 2,
    })
  }
  return boxes
}

function iou(a, b) {
  const w = Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1)
  const h = Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1)
  if (w <= 0 || h <= 0) return 0
  const overlap = w * h
  const area = (box) => (box.x2 - box.x1) * (box.y2 - box.y1)
  return overlap / (area(a) + area(b) - overlap)
}

/** Boxes of different foods overlapping more than this are one object given two names. */
const SAME_OBJECT_IOU = 0.9
/** A class scoring at least this on a box is offered as another name for it. */
const ALTERNATIVE_MIN = 0.05
const MAX_ALTERNATIVES = 4

/**
 * One food per object: when boxes of different foods sit almost exactly on top of each other
 * (a model can call one papaya papaya, pumpkin and sweet potato), keep the most confident.
 * Different foods that only partly overlap, like an onion in front of a potato, stay. The names
 * that lost become the kept box's `alternatives`.
 */
export function oneLabelPerBox(boxes, threshold = SAME_OBJECT_IOU) {
  const kept = []
  for (const box of [...boxes].sort((a, b) => b.score - a.score)) {
    const same = kept.find((k) => iou(k, box) > threshold)
    if (same) same.lost.push(box.label)
    else kept.push({ ...box, lost: [] })
  }
  // Names that lost on the same object come first (they were confident), then the model's own
  // runner-up scores.
  return kept.map(({ lost, ...box }) => ({
    ...box,
    alternatives: [...new Set([...lost, ...(box.alternatives ?? [])])].filter(
      (name) => name !== box.label,
    ),
  }))
}

/**
 * Keep the most confident box of each overlapping group of the same food (non-maximum
 * suppression). Different foods may overlap: an onion in front of a potato is two things.
 */
export function nms(boxes, threshold = NMS_IOU) {
  const kept = []
  for (const box of [...boxes].sort((a, b) => b.score - a.score)) {
    if (kept.length >= MAX_BOXES) break
    if (kept.every((k) => k.label !== box.label || iou(k, box) <= threshold)) kept.push(box)
  }
  return kept
}
