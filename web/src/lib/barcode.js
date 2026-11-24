// Reading product barcodes (EAN-13, UPC-A, EAN-8, UPC-E) from the camera, on the device. Chrome
// on Android has BarcodeDetector built in; iOS Safari and Firefox don't, so the barcode-detector
// ponyfill stands in: the same API on ZXing-C++ in WebAssembly, served from our own build (like
// ONNX Runtime's in lib/detector.js) so it works offline. Only the number goes to the API.
import { useEffect, useState } from 'react'

export const FORMATS = ['ean_13', 'upc_a', 'ean_8', 'upc_e']
const FRAME_MS = 200 // 5 reads a second is plenty for a barcode held still
const HIDDEN_MS = 500

let loading = null

/** The reader, loaded once: { detect(source) -> [{ rawValue, format }] }. */
export function loadBarcodeReader() {
  loading ??= (async () => {
    const Native = globalThis.BarcodeDetector
    if (Native) {
      try {
        const supported = await Native.getSupportedFormats()
        const formats = FORMATS.filter((f) => supported.includes(f))
        if (formats.includes('ean_13')) return new Native({ formats })
      } catch {
        // A BarcodeDetector that can't list its formats: use the ponyfill.
      }
    }
    const [{ BarcodeDetector, prepareZXingModule }, wasm] = await Promise.all([
      import('barcode-detector/ponyfill'),
      import('zxing-wasm/reader/zxing_reader.wasm?url'),
    ])
    prepareZXingModule({
      overrides: {
        locateFile: (path, prefix) => (path.endsWith('.wasm') ? wasm.default : prefix + path),
      },
    })
    return new BarcodeDetector({ formats: FORMATS })
  })().catch((err) => {
    loading = null // let a later visit try again
    throw err
  })
  return loading
}

/** Whether a GS1 code's last digit is its check digit (weights 3, 1, 3, … from the right). */
export function checkDigitOk(code) {
  if (!/^\d{8,14}$/.test(code)) return false
  const digits = [...code].map(Number)
  const check = digits.pop()
  const total = digits.reverse().reduce((sum, d, i) => sum + d * (i % 2 === 0 ? 3 : 1), 0)
  return (10 - (total % 10)) % 10 === check
}

/** A UPC-E (8 digits: number system, 6 digits, check) as the UPC-A it stands for. */
export function expandUpcE(code) {
  if (!/^[01]\d{7}$/.test(code)) return null
  const ns = code[0]
  const [x1, x2, x3, x4, x5, x6] = code.slice(1, 7)
  const check = code[7]
  let body
  if ('012'.includes(x6)) body = `${x1}${x2}${x6}0000${x3}${x4}${x5}`
  else if (x6 === '3') body = `${x1}${x2}${x3}00000${x4}${x5}`
  else if (x6 === '4') body = `${x1}${x2}${x3}${x4}00000${x5}`
  else body = `${x1}${x2}${x3}${x4}${x5}0000${x6}`
  return `${ns}${body}${check}`
}

/**
 * The number to look up for a barcode the reader found, or null for anything that isn't a
 * product barcode with a right check digit (a misread, a QR code).
 */
export function productCode({ rawValue, format }) {
  const raw = String(rawValue ?? '').trim()
  const code = format === 'upc_e' ? expandUpcE(raw) : raw
  if (!code || ![8, 12, 13].includes(code.length)) return null
  return checkDigitOk(code) ? code : null
}

/**
 * Read barcodes from the video over and over while `running`, pausing while the tab is hidden.
 * `code` is set once the same product code is read on two frames in a row.
 * reader: 'loading' | 'ready' | 'unavailable' (this browser can't read barcodes)
 */
export function useBarcodeScan(videoRef, running) {
  const [code, setCode] = useState(null)
  const [reader, setReader] = useState('loading')

  useEffect(() => {
    if (!running) return
    const stop = new AbortController()
    const { signal } = stop
    const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

    async function loop() {
      let detector
      try {
        detector = await loadBarcodeReader()
      } catch {
        if (!signal.aborted) setReader('unavailable')
        return
      }
      if (signal.aborted) return
      setReader('ready')
      let last = null
      while (!signal.aborted) {
        const started = performance.now()
        const video = videoRef.current
        if (document.hidden || !video || video.readyState < 2) {
          await wait(HIDDEN_MS)
          continue
        }
        let found = null
        try {
          const barcodes = await detector.detect(video)
          found = barcodes.map(productCode).find(Boolean) ?? null
        } catch {
          // One bad frame (the video resizing) isn't the end; the next one is tried.
        }
        if (signal.aborted) return
        if (found && found === last) {
          setCode(found)
          return
        }
        last = found
        await wait(Math.max(16, FRAME_MS - (performance.now() - started)))
      }
    }
    loop()
    return () => {
      stop.abort()
      setCode(null)
    }
  }, [videoRef, running])

  return { code, reader }
}
