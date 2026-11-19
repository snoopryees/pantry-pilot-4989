import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, AuthError } from '../api/client'
import Button from '../components/Button'
import CropReceipt from '../components/CropReceipt'
import ScanModeSwitch from '../components/ScanModeSwitch'
import { BackLink, PageHeader, Screen } from '../components/Screen'
import { setScan } from '../lib/receiptScan'

const GUIDE_LINES = [70, 110, 90, 110, 80, 110, 96, 56]

// How to take a photo the receipt reader reads well (it was trained on flat, cropped receipts).
const PHOTO_TIPS = [
  'Lay the receipt flat on a dark table, not in your hand.',
  'Hold your phone straight above it, so the receipt fills the frame side to side.',
  'Use good light with no shadows. Skip the flash if it makes a shiny spot.',
  'Long receipt? Still take one photo of the whole thing, without folding it.',
  'Tap the item lines to focus before you take the photo.',
]

// 02 Scan receipt
// Take photo opens the phone's own camera app (a file input with capture="environment"): full
// resolution, autofocus and HDR beat an in-page viewfinder for reading small digits. Add loose
// items is different: it needs a live in-page camera to draw the detector's boxes.
export default function ScanReceipt() {
  const navigate = useNavigate()
  const cameraInput = useRef(null)
  const uploadInput = useRef(null)
  const [busy, setBusy] = useState(false)
  const [photo, setPhoto] = useState(null)

  function handleFile(e) {
    const file = e.target.files?.[0]
    e.target.value = '' // so picking the same photo again after Retake still fires
    // The preview URL is made here, not in an effect, and let go of on Retake.
    if (file) setPhoto({ file, url: URL.createObjectURL(file) })
  }

  async function read(corners) {
    setBusy(true)
    let scan
    try {
      scan = await api.startReceiptScan(photo.file, corners)
    } catch (err) {
      if (err instanceof AuthError) throw err
      // No API: the old way, which shows the sample receipt (it can't be saved).
      const receipt = await api.uploadReceipt(photo.file, corners)
      return navigate('/app/scan/review', { state: { receipt } })
    }
    URL.revokeObjectURL(photo.url)
    if (scan.status === 'ready') {
      // Already read (the sample, when the reader isn't installed): straight to Review.
      return navigate('/app/scan/review', { state: { receipt: scan.receipt, scanId: scan.id } })
    }
    // It's read in the background: back to Home, where the banner says when it's ready.
    setScan(scan)
    navigate('/app')
  }

  if (photo) {
    const retake = () => {
      URL.revokeObjectURL(photo.url)
      setPhoto(null)
    }
    return <CropReceipt url={photo.url} onRetake={retake} onUse={read} />
  }

  return (
    <Screen>
      <BackLink />
      <ScanModeSwitch />
      <PageHeader
        title="Scan receipt"
        subtitle="Take a photo of the whole receipt. We read it while you keep using the app."
      />

      <div className="flex gap-4 rounded-card border border-line bg-surface p-4">
        {/* A receipt drawn in grey: what the photo should look like, not a viewfinder. */}
        <div
          aria-hidden="true"
          className="flex w-28 shrink-0 flex-col gap-2 rounded-lg border-2 border-dashed border-line bg-canvas px-3 py-4"
        >
          {GUIDE_LINES.map((w, i) => (
            <span
              key={i}
              className="h-1 max-w-full rounded-full bg-neutral-bg"
              style={{ width: w }}
            />
          ))}
        </div>
        <section aria-label="Photo tips" className="text-[13px] text-ink-muted">
          <h2 className="mb-1.5 text-sm font-semibold text-ink">For a photo that reads well</h2>
          <ul className="flex list-disc flex-col gap-1 pl-4">
            {PHOTO_TIPS.map((tip) => (
              <li key={tip}>{tip}</li>
            ))}
          </ul>
        </section>
      </div>

      <div className="mt-auto flex flex-col gap-3 pt-8">
        {busy && (
          <p role="status" className="text-center text-sm text-ink-muted">
            Reading receipt…
          </p>
        )}
        <Button disabled={busy} onClick={() => cameraInput.current?.click()}>
          Take photo
        </Button>
        <Button variant="secondary" disabled={busy} onClick={() => uploadInput.current?.click()}>
          Upload a photo
        </Button>
      </div>

      <input
        ref={cameraInput}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={handleFile}
      />
      <input
        ref={uploadInput}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={handleFile}
      />
    </Screen>
  )
}
