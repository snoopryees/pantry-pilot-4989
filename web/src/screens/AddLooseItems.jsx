import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import Button from '../components/Button'
import HaulPhotoEditor from '../components/HaulPhotoEditor'
import ItemRow from '../components/ItemRow'
import LabelSheet from '../components/LabelSheet'
import ScanModeSwitch from '../components/ScanModeSwitch'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { captureFrame, detectFile, DetectorUnavailable } from '../lib/detector'
import { daysUntil, expiryLabel, expiryVariant, formatShortDate } from '../lib/expiry'
import { cameraSupported, useCamera, useLiveDetections } from '../lib/useCamera'
import { estimateBox, photoPixels } from '../lib/estimateBox'
import { foodName } from '../lib/foodCandidates'
import { shareTrainingPhoto } from '../lib/trainingPhoto'
import { setPantryItems } from '../lib/usePantry'
import { squareRegion } from '../lib/yolo'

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

// What the toolbar says about a box drawn by a tap, by how its size was guessed.
const ESTIMATE_NOTE = {
  detector: (box) =>
    box.label || box.alternatives.length === 0
      ? 'Box from the detector’s weaker guesses. '
      : `The detector wasn’t sure, but it might be ${foodName(box.alternatives[0])}. `,
  colour: () => 'Box guessed from the colour around your tap. ',
}

const DETECTOR_BADGE = {
  loading: 'Loading detector…',
  unavailable: "Detector isn't set up. You can still take a photo.",
}

/**
 * The square in the middle of the camera frame that the live detector looks at, so the user
 * keeps the food inside it.
 */
function AimGuide({ size }) {
  const area = squareRegion(size.w, size.h)
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute rounded-md border-2 border-dashed border-white/80"
      style={{ left: pct(area.x), top: pct(area.y), width: pct(area.w), height: pct(area.h) }}
    >
      <span className="absolute top-2 left-1/2 -translate-x-1/2 rounded bg-scan/80 px-2 py-0.5 text-[11px] whitespace-nowrap text-white">
        Keep the food inside the square
      </span>
    </div>
  )
}

/** Live camera with boxes drawn as foods are spotted, and a shutter that freezes the frame. */
function LiveCamera({ onCapture, onPhoto, onUpload }) {
  const { videoRef, status, size } = useCamera(true)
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
          {status === 'live' && size && <AimGuide size={size} />}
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
  // { photo (object URL), blob, detections (the detector's own), error, gemini } once a photo
  // is taken; null while on the camera. gemini is how the fallback went when the detector found
  // nothing: 'asking', 'found', 'none' or 'failed' (null when it wasn't needed).
  const [shot, setShot] = useState(null)
  // The boxes after the user's fixes: { id, label (null until a drawn box gets one), confidence,
  // alternatives, fixed (the user chose the label), box }.
  const [boxes, setBoxes] = useState([])
  const [selected, setSelected] = useState(null) // id of the box being moved or resized
  const [labelling, setLabelling] = useState(null) // id of the box whose name is being picked
  const [items, setItems] = useState(null) // null while looking up best-before dates
  const [lookupFailed, setLookupFailed] = useState(false)
  const [removed, setRemoved] = useState(() => new Set()) // names of items left off
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  const [share, setShare] = useState(false) // send the checked photo to the training set
  const nextBoxId = useRef(1)
  const pixels = useRef(null) // the photo's pixels, small, once read (lib/estimateBox.js)
  const shown = useRef(null) // the photo they belong to

  useEffect(() => {
    let active = true
    api
      .getTrainingSettings()
      .then((settings) => active && setShare(settings.share))
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  // Free the photo's memory when it's replaced or the screen closes.
  const photo = shot?.photo
  useEffect(() => () => photo && URL.revokeObjectURL(photo), [photo])

  const toAdd = (items ?? []).filter((item) => !removed.has(item.name))

  // The newest lookup wins: fixing two names quickly sends two, and they can come back in any order.
  const lookups = useRef(0)

  async function lookUp(current) {
    const labelled = current.filter((b) => b.label)
    const run = ++lookups.current
    setItems(null)
    setLookupFailed(false)
    if (labelled.length === 0) return setItems([])
    try {
      const { items: found } = await api.lookupHaul(
        labelled.map(({ id, label, confidence }) => ({ id, label, confidence: confidence ?? 1 })),
      )
      if (run === lookups.current) setItems(found)
    } catch {
      if (run === lookups.current) setLookupFailed(true)
    }
  }

  function show({ photo, detections, hints = [], error }) {
    const start = detections.map((d) => ({
      ...d,
      alternatives: d.alternatives ?? [],
      fixed: false,
    }))
    // Nothing found on the phone (or no detector on it): Gemini has a look instead.
    const ask = detections.length === 0 && (!error || error instanceof DetectorUnavailable)
    setShot({
      photo: URL.createObjectURL(photo),
      blob: photo,
      detections,
      hints,
      error,
      gemini: ask ? 'asking' : null,
    })
    // A small copy of the photo's pixels, for estimating a box where the user taps.
    pixels.current = null
    photoPixels(photo).then((read) => {
      if (shown.current === photo) pixels.current = read
    })
    shown.current = photo
    setBoxes(start)
    setSelected(null)
    setLabelling(null)
    setRemoved(new Set())
    setFailed(false)
    setChecking(false)
    if (ask) askGemini(photo)
    else if (error) setItems([])
    else lookUp(start)
  }

  /** The fallback: the photo goes to Gemini, and its boxes start the editor like the detector's. */
  async function askGemini(photo) {
    setItems(null)
    setLookupFailed(false)
    try {
      const found = await api.identifyHaul(photo)
      if (shown.current !== photo) return // retaken meanwhile
      const start = found.map((d) => ({ ...d, fixed: false, suggested: true }))
      setBoxes(start)
      setShot((current) => ({ ...current, gemini: found.length > 0 ? 'found' : 'none' }))
      lookUp(start)
    } catch {
      if (shown.current !== photo) return
      setShot((current) => ({ ...current, gemini: 'failed' }))
      setItems([])
    }
  }

  // Fixing what the detector found. Names change the pantry rows, so they're looked up again;
  // moving a box only changes the training photo.
  function relabel(id, label) {
    const next = boxes.map((b) => (b.id === id ? { ...b, label, fixed: true } : b))
    setBoxes(next)
    setLabelling(null)
    lookUp(next)
  }

  function removeBox(id) {
    const next = boxes.filter((b) => b.id !== id)
    setBoxes(next)
    setLabelling(null)
    setSelected(null)
    if (boxes.find((b) => b.id === id)?.label) lookUp(next)
  }

  /** A tap where a food was missed: a box estimated around it, or `square` when there's no guess. */
  function addBox(square, point) {
    const id = `u${nextBoxId.current++}`
    const guess = estimateBox({
      point,
      hints: shot?.hints,
      pixels: pixels.current,
      existing: boxes.map((b) => b.box),
    })
    setBoxes((current) => [
      ...current,
      {
        id,
        label: null,
        confidence: 1,
        alternatives: guess?.labels ?? [],
        fixed: true,
        estimated: guess?.from ?? null,
        box: guess?.box ?? square,
      },
    ])
    setSelected(id)
  }

  function moveBox(id, box) {
    setBoxes((current) => current.map((b) => (b.id === id ? { ...b, box } : b)))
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
    setBoxes([])
    setSelected(null)
    setItems(null)
    setLookupFailed(false)
    if (!hasCamera) cameraInput.current?.click()
  }

  function toggle(name) {
    setRemoved((current) => {
      const next = new Set(current)
      if (next.has(name)) next.delete(name)
      else next.add(name)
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
          // One box is one piece, so the photo's count starts "how much is left".
          quantity: item.count,
          unit: 'count',
          note: item.count > 1 ? `${item.count} from haul photo` : 'from haul photo',
        })),
      )
      setPantryItems((current) => (current ? [...current, ...saved] : current))
      // The checked photo goes to the detector's training set, fixes and all. It carries on in
      // the background after the screen closes, and a failure doesn't matter to the pantry.
      if (share) {
        shareTrainingPhoto({ photo: shot.blob, boxes, detected: shot.detections })
      }
      // Replace this screen so going back can't add the same haul twice.
      navigate('/app/pantry', { replace: true })
    } catch {
      setFailed(true)
      setSaving(false)
    }
  }

  const openCamera = () => cameraInput.current?.click()
  const openUpload = () => uploadInput.current?.click()

  const selectedBox = boxes.find((b) => b.id === selected)
  const labelled = boxes.find((b) => b.id === labelling)

  let body
  if (shot) {
    const asking = shot.gemini === 'asking'
    // The detector's problem only matters when Gemini didn't find anything either.
    const detectorError = shot.error && shot.gemini !== 'found'

    body = (
      <>
        <HaulPhotoEditor
          photo={shot.photo}
          boxes={boxes}
          selectedId={selected}
          onSelect={setSelected}
          onOpen={setLabelling}
          onCreate={addBox}
          onChange={moveBox}
        />
        {selectedBox ? (
          <div className="mt-3 flex flex-col gap-2">
            <p className="text-sm text-ink-muted">
              {ESTIMATE_NOTE[selectedBox.estimated]?.(selectedBox)}
              Drag the box or its corners to fit the food.
              {!selectedBox.label && ' Then choose what it is.'}
            </p>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => setLabelling(selectedBox.id)}>
                {selectedBox.label ? 'Change food' : 'Choose food'}
              </Button>
              <Button variant="secondary" onClick={() => setSelected(null)}>
                Done
              </Button>
            </div>
          </div>
        ) : (
          <p className="mt-3 text-sm text-ink-muted">
            Wrong name? Tap its box. Missed something? Tap where it is in the photo.
          </p>
        )}

        {asking && (
          <p role="status" className="mt-4 text-sm text-ink-muted">
            The detector didn&apos;t spot any food, so Gemini is looking at the photo…
          </p>
        )}

        {shot.gemini === 'found' && (
          <p role="note" className="mt-4 text-sm text-ink-muted">
            Gemini suggested these. Check each name before you add them.
          </p>
        )}

        {detectorError && !asking && (
          <p role="alert" className="mt-4 text-sm text-ink-muted">
            {shot.error instanceof DetectorUnavailable
              ? "The grocery detector isn't set up on this device yet, so nothing was found."
              : "We couldn't check that photo. Try another one."}
          </p>
        )}

        {lookupFailed && (
          <div role="alert" className="mt-4 flex flex-col gap-2 text-sm text-urgent-fg">
            <p>We couldn&apos;t look up best-before dates. Check your connection.</p>
            <Button variant="secondary" onClick={() => lookUp(boxes)}>
              Try again
            </Button>
          </div>
        )}

        {!detectorError && !asking && !lookupFailed && items === null && (
          <p role="status" className="mt-4 text-sm text-ink-muted">
            Looking up best-before dates…
          </p>
        )}

        {!detectorError && !asking && items?.length === 0 && (
          <p className="mt-4 text-sm text-ink-muted">
            We didn&apos;t spot any loose items. Try a photo from straight above, in good light,
            with the food spread out.
          </p>
        )}

        {items?.length > 0 && (
          <>
            <SectionTitle>
              Found {items.length} {plural(items.length, 'item', 'items')} without a UPC
            </SectionTitle>
            <ul className="flex flex-col gap-2">
              {items.map((item) => {
                const isRemoved = removed.has(item.name)
                const { note, chip } = itemDisplay(item, isRemoved)
                return (
                  <li key={item.id} className={isRemoved ? 'opacity-50' : undefined}>
                    <ItemRow
                      name={displayName(item)}
                      note={note}
                      chip={chip}
                      onClick={() => toggle(item.name)}
                    />
                  </li>
                )
              })}
            </ul>
            <p className="mt-2 text-sm text-ink-muted">Tap an item to leave it off.</p>
          </>
        )}

        <div className="mt-auto flex flex-col gap-3 pt-8">
          {share && (
            <p role="note" className="text-xs text-ink-muted">
              When you add these, this photo and its boxes help train the grocery detector. You can
              turn this off on the Profile tab.
            </p>
          )}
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
      <ScanModeSwitch />
      <PageHeader
        title="Add loose items"
        subtitle="No receipt? Point your camera down at your groceries to add produce and meat."
      />
      {body}

      <LabelSheet
        target={
          labelled && {
            label: labelled.label,
            alternatives: labelled.alternatives,
            isNew: labelled.id.startsWith('u'),
          }
        }
        onPick={(label) => relabel(labelling, label)}
        onRemove={() => removeBox(labelling)}
        onClose={() => setLabelling(null)}
      />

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
