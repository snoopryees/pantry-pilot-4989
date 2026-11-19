// The grocery detector, running on the device with ONNX Runtime Web (WebGPU when the browser has
// it, WebAssembly otherwise). Photos never leave the phone: only the labels go to the API.
//
// Two models, both gitignored like other weights, so each developer exports them once:
// - main: a YOLO26 export, web/public/models/grocery.onnx plus grocery.labels.json (the class
//   names), made by ml/grocery_detector/export_web.py. VITE_DETECTOR_MODEL can point elsewhere.
// - backup: an open-vocabulary YOLO (YOLOE or YOLO-World) told our food names, grocery-backup.onnx
//   plus grocery-backup.labels.json, made by ml/grocery_detector/export_backup.py.
//   VITE_BACKUP_DETECTOR_MODEL can point elsewhere. It's used when the main model isn't set up,
//   and for a photo the main model found nothing in.
import { FOOD_LABELS } from '../data/haulFoods'
import { decode, INPUT_SIZE, letterbox, PAD_GREY, toInput } from './yolo'

const MODELS = {
  main: import.meta.env.VITE_DETECTOR_MODEL ?? '/models/grocery.onnx',
  backup: import.meta.env.VITE_BACKUP_DETECTOR_MODEL ?? '/models/grocery-backup.onnx',
}
const MIN_CONFIDENCE = 0.35

/** The model files aren't there (not exported yet) or can't run on this device. */
export class DetectorUnavailable extends Error {}

let runtime = null // ONNX Runtime, imported once for both models
const loading = {}

function loadRuntime() {
  runtime ??= Promise.all([
    import('onnxruntime-web/webgpu'),
    import('onnxruntime-web/ort-wasm-simd-threaded.jsep.wasm?url'),
    import('onnxruntime-web/ort-wasm-simd-threaded.jsep.mjs?url'),
  ]).then(([ort, wasm, mjs]) => {
    // Serve ONNX Runtime's WebAssembly from our own build, so it works offline.
    ort.env.wasm.wasmPaths = { wasm: wasm.default, mjs: mjs.default }
    return ort
  })
  runtime.catch(() => (runtime = null))
  return runtime
}

/**
 * Load a model once. Resolves to { ort, session, labels }; rejects with DetectorUnavailable.
 * @param {'main' | 'backup'} kind
 */
export function loadDetector(kind = 'main') {
  const modelUrl = MODELS[kind]
  loading[kind] ??= (async () => {
    const labelsRes = await fetch(modelUrl.replace(/\.onnx$/, '.labels.json'))
    if (!labelsRes.ok) throw new DetectorUnavailable(`No ${kind} detector model at ${modelUrl}`)
    const labels = await labelsRes.json()
    const ort = await loadRuntime()
    const executionProviders = 'gpu' in navigator ? ['webgpu', 'wasm'] : ['wasm']
    const session = await ort.InferenceSession.create(modelUrl, { executionProviders })
    return { ort, session, labels }
  })().catch((err) => {
    loading[kind] = null // let a later call try again
    throw err instanceof DetectorUnavailable ? err : new DetectorUnavailable(err.message)
  })
  return loading[kind]
}

/**
 * Detect with the main model, and with the backup when the main one isn't set up or finds
 * nothing. `run(kind)` detects with one model. Resolves to { detections, model }, where `model`
 * says which one found them. Rejects with DetectorUnavailable only when neither is set up.
 * @param {(kind: 'main' | 'backup') => Promise<object[]>} run
 */
export async function detectWithBackup(run) {
  let mainMissing = null
  try {
    const found = await run('main')
    if (found.length) return { detections: found, model: 'main' }
  } catch (err) {
    if (!(err instanceof DetectorUnavailable)) throw err
    mainMissing = err
  }
  try {
    return { detections: await run('backup'), model: 'backup' }
  } catch (err) {
    if (!(err instanceof DetectorUnavailable)) throw err
    // The main model ran and found nothing, and there's no backup: that's just nothing found.
    if (!mainMissing) return { detections: [], model: 'main' }
    throw mainMissing
  }
}

let canvas = null
// One run at a time: a session can't run twice at once, and the live loop and the shutter share it.
let queue = Promise.resolve()

const sizeOf = (source) => ({
  w: source.videoWidth || source.naturalWidth || source.width,
  h: source.videoHeight || source.naturalHeight || source.height,
})

/**
 * Find foods in a video frame, image or canvas with one model (see detectWithBackup).
 * @param {'main' | 'backup'} kind
 * @returns {Promise<{ label: string, confidence: number, box: { x: number, y: number, w: number, h: number } }[]>}
 *   boxes as fractions of the source's width and height, only foods in FOOD_LABELS.
 */
export function detect(source, kind = 'main') {
  const run = queue.then(async () => {
    const { ort, session, labels } = await loadDetector(kind)
    const { w, h } = sizeOf(source)
    if (!w || !h) return []
    const fit = letterbox(w, h)

    canvas ??= document.createElement('canvas')
    canvas.width = INPUT_SIZE
    canvas.height = INPUT_SIZE
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    const grey = Math.round(PAD_GREY * 255)
    ctx.fillStyle = `rgb(${grey}, ${grey}, ${grey})`
    ctx.fillRect(0, 0, INPUT_SIZE, INPUT_SIZE)
    ctx.drawImage(source, fit.padX, fit.padY, fit.w, fit.h)
    const pixels = ctx.getImageData(0, 0, INPUT_SIZE, INPUT_SIZE).data

    const input = new ort.Tensor('float32', toInput(pixels), [1, 3, INPUT_SIZE, INPUT_SIZE])
    const outputs = await session.run({ [session.inputNames[0]]: input })
    const output = outputs[session.outputNames[0]]
    try {
      const data = await output.getData()
      const found = decode(data, output.dims, labels, fit, w, h, MIN_CONFIDENCE)
      return found.filter((d) => FOOD_LABELS.has(d.label))
    } catch (err) {
      // The wrong kind of model (e.g. an old YOLO11 export): not set up, as far as the user goes.
      if (import.meta.env.DEV) console.warn('[detector]', err.message)
      throw new DetectorUnavailable(err.message)
    } finally {
      input.dispose()
      output.dispose()
    }
  })
  queue = run.catch(() => {})
  return run
}

const withIds = (found) => found.map((d, i) => ({ id: `d${i + 1}`, ...d }))

/**
 * Freeze the current camera frame at full resolution and detect on it, with the backup model if
 * the main one isn't set up or finds nothing. `model` says which one found the foods.
 * @returns {Promise<{ photo: Blob, detections: object[], model?: 'main' | 'backup', error?: Error }>}
 */
export async function captureFrame(video) {
  const still = document.createElement('canvas')
  still.width = video.videoWidth
  still.height = video.videoHeight
  still.getContext('2d').drawImage(video, 0, 0)
  const photo = await new Promise((resolve) => still.toBlob(resolve, 'image/jpeg', 0.9))
  try {
    const { detections, model } = await detectWithBackup((kind) => detect(still, kind))
    return { photo, detections: withIds(detections), model }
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
    const { detections, model } = await detectWithBackup((kind) => detect(image, kind))
    return { photo: file, detections: withIds(detections), model }
  } catch (error) {
    return { photo: file, detections: [], error }
  } finally {
    URL.revokeObjectURL(url)
  }
}
