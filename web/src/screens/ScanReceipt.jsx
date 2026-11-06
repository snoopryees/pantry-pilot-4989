import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'

const GUIDE_LINES = [120, 194, 160, 194, 140, 194, 170, 100]

// 02 Scan receipt
// MVP: the shutter opens the phone camera through a file input (capture="environment").
// A live getUserMedia viewfinder can replace this later.
export default function ScanReceipt() {
  const navigate = useNavigate()
  const cameraInput = useRef(null)
  const uploadInput = useRef(null)
  const [busy, setBusy] = useState(false)

  async function handleFile(e) {
    const file = e.target.files?.[0]
    if (!file) return
    setBusy(true)
    const receipt = await api.uploadReceipt(file)
    navigate('/app/scan/review', { state: { receipt } })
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

      <div className="flex h-[420px] w-[250px] max-w-full flex-col gap-3 rounded-xl border-2 border-dashed border-white bg-white/6 px-7 pt-8">
        {GUIDE_LINES.map((w, i) => (
          <span key={i} className="h-1.5 rounded-full bg-white/18" style={{ width: w }} />
        ))}
      </div>

      <div className="flex flex-col items-center gap-1 text-center">
        <p className="text-base font-semibold">
          {busy ? 'Reading receipt…' : 'Fit the whole receipt in the frame'}
        </p>
        <p className="text-[13px] text-scan-muted">Works best with receipts that print UPCs</p>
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
        <Link to="/app/scan/loose" className="text-[15px] font-medium">
          Tips
        </Link>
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
