import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { captureFrame, detectFile, DetectorUnavailable } from '../lib/detector'
import { daysUntil, expiryLabel, expiryVariant, formatShortDate } from '../lib/expiry'
import { cameraSupported, useCamera, useLiveDetections } from '../lib/useCamera'
import { setPantryItems } from '../lib/usePantry'

const pct = (fraction) => `${fraction * 100}%`
const plural = (n, one, many) => (n === 1 ? one : many)
const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1)
const displayName = (item) => (item.count > 1 ? `${item.name} × ${item.count}` : item.name)

function itemDisplay(item, removed) {
  if (removed) return { note: "Won't be added", chip: { variant: 'neutral', label: 'Left off' } }
  const where = capitalize(item.storage)
  if (!item.bestBefore) {
    return { note: where, chip: { variant: 'neutral', label: expiryLabel(null) } }
  }
  const days = daysUntil(item.bestBefore)
  return {
    note: `${where} · est. best-before ${formatShortDate(item.bestBefore)}`,
    chip: { variant: expiryVariant(days), label: expiryLabel(days) },
  }
}

/** A labelled box around each detection. Boxes are fractions of the photo or video. */
function Boxes({ detections }) {
  return detections.map(({ label, confidence, box }, i) => (
    <div
      key={i}
      className="absolute rounded-md border-2 border-primary"
      style={{ left: pct(box.x), top: pct(box.y), width: pct(box.w), height: pct(box.h) }}
    >
      <span className="absolute -top-5 left-0 rounded bg-primary px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap text-white">
        {label} {confidence.toFixed(2)}
      </span>
    </div>
  ))
}

function EmptyFrame({ children }) {
  return (
    <div className="relative flex aspect-350/250 w-full flex-col justify-end overflow-hidden rounded-card bg-neutral-bg p-4">
      <span className="absolute top-3 left-3 text-xs text-ink-muted">Top-view haul photo</span>
      {children}
    </div>
  )
}

const CAMERA_PROBLEM = {
  denied: 'Camera access is blocked. Allow it in your browser settings, or use a photo instead.',
  error: "We couldn't start the camera. Use a photo instead.",
}

const DETECTOR_BADGE = {
  loading: 'Loading detector…',
  backup: 'Using the backup detector. It knows more foods but is less sure.',
  unavailable: "Detector isn't set up. You can still take a photo.",
}

/** Live camera with boxes drawn as foods are spotted, and a shutter that freezes the frame. */
function LiveCamera({ onCapture, onPhoto, onUpload }) {
  const { videoRef, status } = useCamera(true)
  const { detections, detector } = useLiveDetections(videoRef, status === 'live')
  const [capturing, setCapturing] = useState(false)

  async function capture() {
    setCapturing(true)
    await onCapture(videoRef.current)
  }

  const problem = CAMERA_PROBLEM[status]
  const badge = DETECTOR_BADGE[detector]

  return (
    <>
      {problem ? (
        <EmptyFrame>
          <p role="alert" className="text-sm text-ink">
            {problem}
          </p>
        </EmptyFrame>
      ) : (
        <div className="relative w-full overflow-hidden rounded-card bg-scan">
          <video
            ref={videoRef}
            muted
            playsInline
            aria-label="Live camera"
            className="block h-auto min-h-48 w-full"
          />
          <Boxes detections={detections} />
          {status === 'live' && badge && (
            <span
              role="status"
              className="absolute right-3 bottom-3 left-3 rounded bg-scan/80 px-2 py-1 text-xs text-white"
            >
              {badge}
            </span>
          )}
        </div>
      )}

      <div className="mt-auto flex flex-col gap-3 pt-8">
        {problem ? (
          <Button onClick={onPhoto}>Take photo</Button>
        ) : (
          <Button onClick={capture} disabled={status !== 'live' || capturing}>
            {capturing ? 'Checking photo…' : 'Take photo'}
          </Button>
        )}
        <Button variant="secondary" onClick={onUpload} disabled={capturing}>
          Upload a photo
        </Button>
      </div>
    </>
  )
}

// 04 Add loose items (grocery detector output)
export default function AddLooseItems() {
  const navigate = useNavigate()
  const cameraInput = useRef(null)
  const uploadInput = useRef(null)
  const [hasCamera] = useState(cameraSupported)
  const [checking, setChecking] = useState(false)
  // { photo (object URL), detections, error, model } once a photo is taken; null while on the
  // camera. `model` is 'backup' when the open-vocabulary backup found the foods.
  const [shot, setShot] = useState(null)
  const [items, setItems] = useState(null) // null while looking up best-before dates
  const [lookupFailed, setLookupFailed] = useState(false)
  const [removed, setRemoved] = useState(() => new Set())
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  // Free the photo's memory when it's replaced or the screen closes.
  const photo = shot?.photo
  useEffect(() => () => photo && URL.revokeObjectURL(photo), [photo])

  const toAdd = (items ?? []).filter((item) => !removed.has(item.id))

  async function lookUp(detections) {
    setItems(null)
    setLookupFailed(false)
    if (detections.length === 0) return setItems([])
    try {
      setItems((await api.lookupHaul(detections)).items)
    } catch {
      setLookupFailed(true)
    }
  }

  function show({ photo, detections, error, model }) {
    setShot({ photo: URL.createObjectURL(photo), detections, error, model })
    setRemoved(new Set())
    setFailed(false)
    setChecking(false)
    if (error) setItems([])
    else lookUp(detections)
  }

  async function handleCapture(video) {
    show(await captureFrame(video))
  }

  async function handleFile(e) {
    const file = e.target.files?.[0]
    e.target.value = '' // so picking the same photo again still fires
    if (!file) return
    setChecking(true)
    show(await detectFile(file))
  }

  function retake() {
    setShot(null)
    setItems(null)
    setLookupFailed(false)
    if (!hasCamera) cameraInput.current?.click()
  }

  function toggle(id) {
    setRemoved((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  async function addToPantry() {
    if (saving || toAdd.length === 0) return
    setSaving(true)
    setFailed(false)
    try {
      const saved = await api.addPantryItems(
        toAdd.map((item) => ({
          name: item.name,
          storage: item.storage,
          bestBefore: item.bestBefore,
          source: 'detector',
          purchasedOn: new Date(),
          note: item.count > 1 ? `${item.count} from haul photo` : 'from haul photo',
        })),
      )
      setPantryItems((current) => (current ? [...current, ...saved] : current))
      // Replace this screen so going back can't add the same haul twice.
      navigate('/app/pantry', { replace: true })
    } catch {
      setFailed(true)
      setSaving(false)
    }
  }

  const openCamera = () => cameraInput.current?.click()
  const openUpload = () => uploadInput.current?.click()

  let body
  if (shot) {
    body = (
      <>
        <div className="relative w-full overflow-hidden rounded-card bg-neutral-bg">
          <img src={shot.photo} alt="Your haul photo" className="block h-auto w-full" />
          <Boxes detections={shot.detections} />
        </div>

        {shot.error && (
          <p role="alert" className="mt-4 text-sm text-ink-muted">
            {shot.error instanceof DetectorUnavailable
              ? "The grocery detector isn't set up on this device yet, so nothing was found."
              : "We couldn't check that photo. Try another one."}
          </p>
        )}

        {lookupFailed && (
          <div role="alert" className="mt-4 flex flex-col gap-2 text-sm text-urgent-fg">
            <p>We couldn&apos;t look up best-before dates. Check your connection.</p>
            <Button variant="secondary" onClick={() => lookUp(shot.detections)}>
              Try again
            </Button>
          </div>
        )}

        {!shot.error && !lookupFailed && items === null && (
          <p role="status" className="mt-4 text-sm text-ink-muted">
            Looking up best-before dates…
          </p>
        )}

        {!shot.error && items?.length === 0 && (
          <p className="mt-4 text-sm text-ink-muted">
            We didn&apos;t spot any loose items. Try a photo from straight above, in good light,
            with the food spread out.
          </p>
        )}

        {items?.length > 0 && shot.model === 'backup' && (
          <p role="note" className="mt-4 text-sm text-ink-muted">
            Found with the backup detector, which is less sure. Check each item before adding it.
          </p>
        )}

        {items?.length > 0 && (
          <>
            <SectionTitle>
              Found {items.length} {plural(items.length, 'item', 'items')} without a UPC
            </SectionTitle>
            <ul className="flex flex-col gap-2">
              {items.map((item) => {
                const isRemoved = removed.has(item.id)
                const { note, chip } = itemDisplay(item, isRemoved)
                return (
                  <li key={item.id} className={isRemoved ? 'opacity-50' : undefined}>
                    <ItemRow
                      name={displayName(item)}
                      note={note}
                      chip={chip}
                      onClick={() => toggle(item.id)}
                    />
                  </li>
                )
              })}
            </ul>
            <p className="mt-2 text-sm text-ink-muted">Tap an item to leave it off.</p>
          </>
        )}

        <div className="mt-auto flex flex-col gap-3 pt-8">
          {failed && (
            <p role="alert" className="text-sm text-urgent-fg">
              That didn&apos;t save. Check your connection and try again.
            </p>
          )}
          <Button onClick={addToPantry} disabled={saving || toAdd.length === 0}>
            {saving
              ? 'Adding…'
              : `Add ${toAdd.length} ${plural(toAdd.length, 'item', 'items')} to pantry`}
          </Button>
          <Button variant="secondary" onClick={retake}>
            Retake photo
          </Button>
        </div>
      </>
    )
  } else if (checking) {
    body = (
      <EmptyFrame>
        <p role="status" className="text-sm text-ink-muted">
          Looking for loose items…
        </p>
      </EmptyFrame>
    )
  } else if (hasCamera) {
    body = <LiveCamera onCapture={handleCapture} onPhoto={openCamera} onUpload={openUpload} />
  } else {
    body = (
      <>
        <EmptyFrame />
        <div className="mt-auto flex flex-col gap-3 pt-8">
          <Button onClick={openCamera}>Take photo</Button>
          <Button variant="secondary" onClick={openUpload}>
            Upload a photo
          </Button>
        </div>
      </>
    )
  }

  return (
    <Screen>
      <BackLink />
      <PageHeader
        title="Add loose items"
        subtitle="Point your camera down at your groceries to catch produce and meat without a UPC."
      />
      {body}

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
