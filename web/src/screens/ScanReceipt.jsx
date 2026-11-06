import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api } from '../api/client'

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
    navigate('/scan/review', { state: { receipt } })
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col bg-ink px-5 pt-safe pb-[max(env(safe-area-inset-bottom),24px)] text-white">
      <div className="flex items-center justify-between py-2">
        <Link to="/" className="text-sm">
          Cancel
        </Link>
        <h1 className="font-semibold">Scan receipt</h1>
        <button type="button" className="text-sm" disabled>
          Flash
        </button>
      </div>

      <div className="mx-auto mt-5 flex aspect-[250/420] w-[64%] flex-col gap-3 rounded-2xl border-2 border-dashed border-white/50 bg-white/5 p-7">
        {[48, 78, 64, 78, 56, 78, 68, 40].map((w, i) => (
          <span key={i} className="h-1.5 rounded-full bg-white/25" style={{ width: `${w}%` }} />
        ))}
      </div>

      <div className="mt-5 text-center">
        <p className="font-medium">
          {busy ? 'Reading receipt…' : 'Fit the whole receipt in the frame'}
        </p>
        <p className="mt-1 text-sm text-white/60">Works best with receipts that print UPCs</p>
      </div>

      <div className="mt-auto flex items-center justify-between px-6">
        <button type="button" className="text-sm" onClick={() => uploadInput.current?.click()}>
          Upload
        </button>
        <button
          type="button"
          aria-label="Take photo"
          disabled={busy}
          onClick={() => cameraInput.current?.click()}
          className="size-18 rounded-full border-4 border-white bg-white/90 ring-4 ring-white/30 disabled:opacity-50"
        />
        <Link to="/scan/loose" className="text-sm">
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
