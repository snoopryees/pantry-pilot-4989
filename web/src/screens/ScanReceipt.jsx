import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, AuthError } from '../api/client'
import CropReceipt from '../components/CropReceipt'
import { setScan } from '../lib/receiptScan'

const GUIDE_LINES = [120, 194, 160, 194, 140, 194, 170, 100]

// How to take a photo the receipt reader reads well (it was trained on flat, cropped receipts).
const PHOTO_TIPS = [
  'Lay the receipt flat on a dark table, not in your hand.',
  'Hold your phone straight above it, so the receipt fills the frame side to side.',
  'Use good light with no shadows. Skip the flash if it makes a shiny spot.',
  'Long receipt? Still take one photo of the whole thing, without folding it.',
  'Tap the item lines to focus before you take the photo.',
]

// 02 Scan receipt
// MVP: the shutter opens the phone camera through a file input (capture="environment").
// A live getUserMedia viewfinder can replace this later.
export default function ScanReceipt() {
  const navigate = useNavigate()
  const cameraInput = useRef(null)
  const uploadInput = useRef(null)
  const [busy, setBusy] = useState(false)
  const [showTips, setShowTips] = useState(false)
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
    <main className="mx-auto flex min-h-(--app-h) max-w-md flex-col items-center gap-5 bg-scan px-5 pt-[max(env(safe-area-inset-top),56px)] pb-[max(env(safe-area-inset-bottom),40px)] text-white">
      <div className="flex w-full items-center justify-between">
        <Link to="/app" className="text-[15px] font-medium">
          Cancel
        </Link>
        <h1 className="text-base font-semibold">Scan receipt</h1>
        <button type="button" className="text-[15px] font-medium text-scan-muted" disabled>
          Flash
        </button>
      </div>

      {showTips ? (
        // Shown in the frame's place so the shutter stays on screen.
        <section
          aria-label="Photo tips"
          className="w-full rounded-card bg-white/10 px-5 py-4 text-left text-[14px]"
        >
          <h2 className="mb-2 font-semibold">For a photo that reads well</h2>
          <ul className="flex list-disc flex-col gap-1.5 pl-5">
            {PHOTO_TIPS.map((tip) => (
              <li key={tip}>{tip}</li>
            ))}
          </ul>
        </section>
      ) : (
        <div className="flex h-[420px] w-[250px] max-w-full flex-col gap-3 rounded-xl border-2 border-dashed border-white bg-white/6 px-7 pt-8">
          {GUIDE_LINES.map((w, i) => (
            <span key={i} className="h-1.5 rounded-full bg-white/18" style={{ width: w }} />
          ))}
        </div>
      )}

      <div className="flex flex-col items-center gap-1 text-center">
        <p className="text-base font-semibold">
          {busy ? 'Reading receipt…' : 'Fit the whole receipt in the frame'}
        </p>
        <p className="text-[13px] text-scan-muted">Flat on a table, phone straight above it</p>
      </div>

      <div className="mt-auto flex w-full items-center justify-between px-6">
        <button
          type="button"
          className="text-[15px] font-medium"
          onClick={() => uploadInput.current?.click()}
        >
          Upload
        </button>
        <button
          type="button"
          aria-label="Take photo"
          disabled={busy}
          onClick={() => cameraInput.current?.click()}
          className="relative size-18 disabled:opacity-50"
        >
          <img src="/icons/shutter.svg" alt="" className="absolute -inset-[8.33%] size-[116.67%]" />
        </button>
        <button
          type="button"
          aria-expanded={showTips}
          onClick={() => setShowTips((open) => !open)}
          className="text-[15px] font-medium"
        >
          Tips
        </button>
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
    </main>
  )
}
