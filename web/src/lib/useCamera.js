import { useEffect, useRef, useState } from 'react'
import { detect } from './detector'

const FRAME_MS = 125 // at most 8 detections a second, so phones don't heat up
const HIDDEN_MS = 500 // how often to check whether the tab is visible again

export const cameraSupported = () => Boolean(navigator.mediaDevices?.getUserMedia)

/**
 * The back camera (any camera on a laptop) in a <video>, while `active`.
 * status: 'starting' | 'live' | 'denied' (the user blocked it) | 'error' (no camera, in use, …)
 * Starting again after 'denied' or 'error' needs a remount (a new `key`).
 */
export function useCamera(active) {
  const videoRef = useRef(null)
  const [status, setStatus] = useState('starting')

  useEffect(() => {
    if (!active) return
    const closed = new AbortController()
    const { signal } = closed
    navigator.mediaDevices
      .getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 } },
        audio: false,
      })
      .then(async (stream) => {
        const release = () => stream.getTracks().forEach((track) => track.stop())
        // Closed while the permission prompt was up: let go of the camera straight away.
        if (signal.aborted) return release()
        signal.addEventListener('abort', release)
        const video = videoRef.current
        video.srcObject = stream
        await video.play()
        if (!signal.aborted) setStatus('live')
      })
      .catch((err) => {
        if (!signal.aborted) setStatus(err?.name === 'NotAllowedError' ? 'denied' : 'error')
      })
    return () => {
      closed.abort()
      setStatus('starting')
    }
  }, [active])

  return { videoRef, status }
}

/**
 * Run the detector on the video over and over while `running`, pausing while the tab is hidden.
 * detector: 'loading' | 'ready' | 'unavailable' (no model, or it can't run on this device)
 */
export function useLiveDetections(videoRef, running) {
  const [detections, setDetections] = useState([])
  const [detector, setDetector] = useState('loading')

  useEffect(() => {
    if (!running) return
    const stop = new AbortController()
    const { signal } = stop
    const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

    async function loop() {
      while (!signal.aborted) {
        const started = performance.now()
        const video = videoRef.current
        if (document.hidden || !video || video.readyState < 2) {
          await wait(HIDDEN_MS)
          continue
        }
        try {
          const found = await detect(video)
          if (signal.aborted) return
          setDetections(found)
          setDetector('ready')
        } catch {
          if (!signal.aborted) setDetector('unavailable')
          return
        }
        await wait(Math.max(16, FRAME_MS - (performance.now() - started)))
      }
    }
    loop()
    return () => {
      stop.abort()
      setDetections([])
    }
  }, [videoRef, running])

  return { detections, detector }
}
