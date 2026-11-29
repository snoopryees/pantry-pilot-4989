// The grocery detector, running on the device with ONNX Runtime Web (WebGPU when the browser has
// it, WebAssembly otherwise). Photos never leave the phone: only the labels go to the API.
//
// The model is a YOLO26 export: web/public/models/grocery.onnx plus grocery.labels.json (the class
// names). Both are committed, so the deployed site serves them; `npm run update:detector -- <best.pt>`
// replaces them with a retrained model. VITE_DETECTOR_MODEL can point somewhere else (e.g. a
// Hugging Face URL). Any other model (YOLO11, YOLOv8) is treated as not set up.
import { FOOD_LABELS } from '../data/haulFoods'
import {
  decode,
  INPUT_SIZE,
  letterbox,
  mergeTileDetections,
  PAD_GREY,
  squareCrop,
  squareTiles,
  toInput,
} from './yolo'

const MODEL_URL = import.meta.env.VITE_DETECTOR_MODEL || '/models/grocery.onnx'
const LABELS_URL = MODEL_URL.replace(/\.onnx$/, '.labels.json')
const MIN_CONFIDENCE = 0.35
// Below MIN_CONFIDENCE but above this, a find is kept as a hint: not shown, but when the user
// taps where a food was missed, a hint there gives the new box its shape and a likely name.
const HINT_CONFIDENCE = 0.05

/** The model files aren't there (not exported yet) or can't run on this device. */
export class DetectorUnavailable extends Error {}

let loading = null

/** Load the model once. Resolves to { ort, session, labels }; rejects with DetectorUnavailable. */
export function loadDetector() {
  loading ??= (async () => {
    const labelsRes = await fetch(LABELS_URL)
    if (!labelsRes.ok) throw new DetectorUnavailable(`No detector model at ${MODEL_URL}`)
    const labels = await labelsRes.json()

    const [ort, wasm, mjs] = await Promise.all([
      import('onnxruntime-web/webgpu'),
      import('onnxruntime-web/ort-wasm-simd-threaded.jsep.wasm?url'),
      import('onnxruntime-web/ort-wasm-simd-threaded.jsep.mjs?url'),
    ])
    // Serve ONNX Runtime's WebAssembly from our own build, so it works offline.
    ort.env.wasm.wasmPaths = { wasm: wasm.default, mjs: mjs.default }
    const executionProviders = 'gpu' in navigator ? ['webgpu', 'wasm'] : ['wasm']
    const session = await ort.InferenceSession.create(MODEL_URL, { executionProviders })
    return { ort, session, labels }
  })().catch((err) => {
    loading = null // let a later call try again
    throw err instanceof DetectorUnavailable ? err : new DetectorUnavailable(err.message)
  })
  return loading
}

let canvas = null
// One run at a time: a session can't run twice at once, and the live loop and the shutter share it.
let queue = Promise.resolve()

const sizeOf = (source) => ({
  w: source.videoWidth || source.naturalWidth || source.width,
  h: source.videoHeight || source.naturalHeight || source.height,
})

/** Draw `source` into the model's square input, run the model, and decode its boxes. */
async function runModel(ort, session, labels, source, fit, w, h, minConfidence) {
  canvas ??= document.createElement('canvas')
  canvas.width = INPUT_SIZE // resetting the size also resets the context's settings
  canvas.height = INPUT_SIZE
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  // Shrinking a 12 MP photo to 640 pixels with the default ("low") smoothing skips pixels and
  // changes what the model sees (5 onion boxes instead of 3 on one test photo of garlic).
  ctx.imageSmoothingQuality = 'high'
  if (fit.side) {
    // A square crop (squareCrop, squareTiles) filling the whole input.
    ctx.drawImage(source, fit.sx, fit.sy, fit.side, fit.side, 0, 0, INPUT_SIZE, INPUT_SIZE)
  } else {
    const grey = Math.round(PAD_GREY * 255)
    ctx.fillStyle = `rgb(${grey}, ${grey}, ${grey})`
    ctx.fillRect(0, 0, INPUT_SIZE, INPUT_SIZE)
    ctx.drawImage(source, fit.padX, fit.padY, fit.w, fit.h)
  }
  const pixels = ctx.getImageData(0, 0, INPUT_SIZE, INPUT_SIZE).data

  const input = new ort.Tensor('float32', toInput(pixels), [1, 3, INPUT_SIZE, INPUT_SIZE])
  const outputs = await session.run({ [session.inputNames[0]]: input })
  const output = outputs[session.outputNames[0]]
  try {
    const data = await output.getData()
    return decode(data, output.dims, labels, fit, w, h, minConfidence)
  } catch (err) {
    // The wrong kind of model (e.g. an old YOLO11 export): not set up, as far as the user goes.
    if (import.meta.env.DEV) console.warn('[detector]', err.message)
    throw new DetectorUnavailable(err.message)
  } finally {
    input.dispose()
    output.dispose()
  }
}

/**
 * Find foods in a video frame, image or canvas. `minConfidence` lowers the bar (for hints).
 * How the source is fitted into the model's square input:
 * - default: the whole source, shrunk with grey bars (letterbox)
 * - `square`: only the square in the middle (squareCrop), bigger. The live camera uses it, with a
 *   guide on screen, so small foods are big enough to find.
 * - `tiles`: the whole source letterboxed, then again as two overlapping squares (squareTiles),
 *   one model run each, merged. Stills use it: in the squares every food gets up to 1.8 times
 *   the pixels, and the whole-photo pass keeps foods that span both squares. On test photos of
 *   six small foods it found 82 of 180 instead of 47, for three runs instead of one.
 * @returns {Promise<{ label: string, confidence: number, box: { x: number, y: number, w: number, h: number } }[]>}
 *   boxes as fractions of the source's width and height, only foods in FOOD_LABELS.
 */
export function detect(
  source,
  { minConfidence = MIN_CONFIDENCE, square = false, tiles = false } = {},
) {
  const run = queue.then(async () => {
    const { ort, session, labels } = await loadDetector()
    const { w, h } = sizeOf(source)
    if (!w || !h) return []
    const squares = tiles ? squareTiles(w, h) : []
    const fits = square
      ? [squareCrop(w, h)]
      : [letterbox(w, h), ...(squares.length > 1 ? squares : [])]
    const found = []
    for (const fit of fits) {
      found.push(...(await runModel(ort, session, labels, source, fit, w, h, minConfidence)))
    }
    const merged = fits.length > 1 ? mergeTileDetections(found) : found
    return merged.filter((d) => FOOD_LABELS.has(d.label))
  })
  queue = run.catch(() => {})
  return run
}

const withIds = (found) => found.map((d, i) => ({ id: `d${i + 1}`, ...d }))

/** One run, split into what's shown (`detections`) and what's kept for taps (`hints`). */
async function detectWithHints(source) {
  const all = await detect(source, { minConfidence: HINT_CONFIDENCE, tiles: true })
  return {
    detections: withIds(all.filter((d) => d.confidence >= MIN_CONFIDENCE)),
    hints: all.filter((d) => d.confidence < MIN_CONFIDENCE),
  }
}

/**
 * Freeze the current camera frame at full resolution and detect on it.
 * @returns {Promise<{ photo: Blob, detections: object[], hints?: object[], error?: Error }>}
 */
export async function captureFrame(video) {
  const still = document.createElement('canvas')
  still.width = video.videoWidth
  still.height = video.videoHeight
  still.getContext('2d').drawImage(video, 0, 0)
  const photo = await new Promise((resolve) => still.toBlob(resolve, 'image/jpeg', 0.9))
  try {
    return { photo, ...(await detectWithHints(still)) }
  } catch (error) {
    return { photo, detections: [], error }
  }
}

/** Detect on an uploaded or camera-app photo. Resolves like captureFrame. */
export async function detectFile(file) {
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    return { photo: file, ...(await detectWithHints(image)) }
  } catch (error) {
    return { photo: file, detections: [], error }
  } finally {
    URL.revokeObjectURL(url)
  }
}
