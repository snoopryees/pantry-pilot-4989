import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api, AuthError, isoDate } from '../api/client'
import Button from '../components/Button'
import ScanModeSwitch from '../components/ScanModeSwitch'
import { BackLink, PageHeader, Screen } from '../components/Screen'
import ToggleChip from '../components/ToggleChip'
import { UNITS } from '../lib/amount'
import { checkDigitOk, expandUpcE, useBarcodeScan } from '../lib/barcode'
import { cameraSupported, useCamera } from '../lib/useCamera'
import { setPantryItems } from '../lib/usePantry'

const fieldClass =
  'rounded-button border border-line bg-canvas px-3 py-2 text-base text-ink focus:border-primary focus:outline-none'

const STORAGES = [
  { value: 'fridge', label: 'Fridge' },
  { value: 'freezer', label: 'Freezer' },
  { value: 'pantry', label: 'Pantry' },
]

const CAMERA_PROBLEM = {
  denied: 'Camera access is blocked. Allow it in your browser settings, or type the number below.',
  error: "We couldn't start the camera. Type the number under the barcode instead.",
}

const READER_BADGE = {
  loading: 'Getting the barcode reader ready…',
  unavailable: "This browser can't read barcodes. Type the number below instead.",
}

/** A typed barcode as the number to look up, or null while it isn't a valid one. */
function typedCode(text) {
  const digits = text.replace(/\D/g, '')
  if ([8, 12, 13].includes(digits.length) && checkDigitOk(digits)) return digits
  // Not an EAN-8: an 8-digit number can also be a UPC-E, printed on small packages.
  const upcA = digits.length === 8 ? expandUpcE(digits) : null
  return upcA && checkDigitOk(upcA) ? upcA : null
}

/** Live camera with an aiming box; calls `onCode` once a barcode is read. */
function BarcodeCamera({ onCode }) {
  const { videoRef, status } = useCamera(true)
  const { code, reader } = useBarcodeScan(videoRef, status === 'live')

  useEffect(() => {
    if (!code) return
    navigator.vibrate?.(40)
    onCode(code)
  }, [code, onCode])

  const problem = CAMERA_PROBLEM[status]
  if (problem) {
    return (
      <div className="flex aspect-350/200 w-full flex-col justify-end rounded-card bg-neutral-bg p-4">
        <p role="alert" className="text-sm text-ink">
          {problem}
        </p>
      </div>
    )
  }
  const badge = READER_BADGE[reader]
  return (
    <div className="relative w-full overflow-hidden rounded-card bg-scan">
      <video
        ref={videoRef}
        muted
        playsInline
        aria-label="Live camera"
        className="block h-auto min-h-48 w-full"
      />
      <div
        aria-hidden="true"
        className="absolute inset-x-[12%] top-1/2 h-[34%] -translate-y-1/2 rounded-card border-2 border-white/80"
      />
      <span
        role="status"
        className="absolute right-3 bottom-3 left-3 rounded bg-scan/80 px-2 py-1 text-xs text-white"
      >
        {status === 'live' && badge ? badge : 'Hold the barcode inside the box.'}
      </span>
    </div>
  )
}

/** Look a barcode up by typing the number printed under it. */
function TypeCode({ onCode }) {
  const [text, setText] = useState('')
  const code = typedCode(text)
  const digits = text.replace(/\D/g, '')
  return (
    <form
      className="mt-4 flex flex-col gap-1.5"
      onSubmit={(e) => {
        e.preventDefault()
        if (code) onCode(code)
      }}
    >
      <label htmlFor="barcode-number" className="text-sm font-semibold">
        Or type the barcode number
      </label>
      <div className="flex gap-2">
        <input
          id="barcode-number"
          inputMode="numeric"
          autoComplete="off"
          placeholder="e.g. 068700122002"
          value={text}
          onChange={(e) => setText(e.target.value)}
          className={`${fieldClass} min-w-0 flex-1`}
        />
        <Button type="submit" variant="secondary" className="w-auto! px-4!" disabled={!code}>
          Look up
        </Button>
      </div>
      {digits.length >= 8 && !code && (
        <p className="text-sm text-ink-muted">Check the number: it doesn&apos;t look complete.</p>
      )}
    </form>
  )
}

/** The add-one-item form, pre-filled from the product. */
function ProductForm({ product, onScanAgain, onRetry }) {
  const navigate = useNavigate()
  const [name, setName] = useState(product.name)
  const [storage, setStorage] = useState(product.storage)
  const [bestBefore, setBestBefore] = useState(() => isoDate(product.bestBefore) ?? '')
  const [dateChanged, setDateChanged] = useState(false)
  const [unit, setUnit] = useState(product.unit ?? '')
  const [quantity, setQuantity] = useState(product.quantity == null ? '' : String(product.quantity))
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)

  const tracked = unit !== ''
  const amount = Number(quantity)
  const amountValid = !tracked || (quantity !== '' && Number.isFinite(amount) && amount > 0)
  const canSave = name.trim() !== '' && amountValid && !saving

  // A date the user typed (the package's) stays; otherwise the estimate follows the storage.
  function pickStorage(next) {
    setStorage(next)
    if (!dateChanged) setBestBefore(isoDate(product.estimates[next]) ?? '')
  }

  async function save(e) {
    e.preventDefault()
    if (!canSave) return
    setSaving(true)
    setFailed(false)
    const [year, month, day] = bestBefore ? bestBefore.split('-').map(Number) : []
    try {
      const saved = await api.addPantryItem({
        name: name.trim(),
        storage,
        bestBefore: bestBefore ? new Date(year, month - 1, day) : null,
        source: 'upc',
        upc: product.code,
        purchasedOn: new Date(),
        note: product.found ? product.brand : '',
        quantity: tracked ? amount : null,
        unit: tracked ? unit : null,
      })
      setPantryItems((current) => (current ? [...current, saved] : current))
      // Replace this screen so going back can't add the same item twice.
      navigate('/app/pantry', { replace: true })
    } catch (err) {
      setSaving(false)
      if (!(err instanceof AuthError)) setFailed(true)
    }
  }

  return (
    <form onSubmit={save} className="flex flex-1 flex-col">
      <p role="status" className="text-sm text-ink-muted">
        {product.found
          ? `Barcode ${product.code}${product.brand ? ` · ${product.brand}` : ''}`
          : product.unavailable
            ? `The product database didn't answer for barcode ${product.code}. Try again, or type what it is.`
            : `We couldn't find barcode ${product.code}. Type what it is.`}
      </p>
      {product.unavailable && (
        <Button variant="secondary" className="mt-3" onClick={onRetry}>
          Try again
        </Button>
      )}

      <div className="mt-4 flex flex-col gap-1.5">
        <label htmlFor="product-name" className="text-sm font-semibold">
          Name
        </label>
        <input
          id="product-name"
          value={name}
          maxLength={120}
          autoFocus={!product.found}
          onChange={(e) => setName(e.target.value)}
          className={fieldClass}
        />
      </div>

      <div className="mt-4 flex flex-col gap-1.5">
        <label htmlFor="product-unit" className="text-sm font-semibold">
          Amount
        </label>
        <div className="flex gap-2">
          {tracked && (
            <input
              aria-label="Quantity"
              type="number"
              inputMode="decimal"
              min="0"
              step="any"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className={`${fieldClass} w-28 min-w-0`}
            />
          )}
          <select
            id="product-unit"
            value={unit}
            onChange={(e) => setUnit(e.target.value)}
            className={`${fieldClass} min-w-0 flex-1`}
          >
            <option value="">Not tracked</option>
            {UNITS.map((u) => (
              <option key={u.value} value={u.value}>
                {u.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <fieldset className="mt-4 flex flex-col gap-1.5">
        <legend className="mb-1.5 text-sm font-semibold">Where it&apos;s kept</legend>
        <div className="flex flex-wrap gap-2">
          {STORAGES.map((s) => (
            <ToggleChip
              key={s.value}
              pressed={storage === s.value}
              onClick={() => pickStorage(s.value)}
            >
              {s.label}
            </ToggleChip>
          ))}
        </div>
      </fieldset>

      <div className="mt-4 flex flex-col gap-1.5">
        <label htmlFor="product-best-before" className="text-sm font-semibold">
          Best before
        </label>
        <input
          id="product-best-before"
          type="date"
          value={bestBefore}
          onChange={(e) => {
            setBestBefore(e.target.value)
            setDateChanged(true)
          }}
          className={`${fieldClass} self-start`}
        />
        <p className="text-sm text-ink-muted">
          {dateChanged
            ? 'Your date.'
            : 'Estimated best-before guidance. Use the date on the package if it has one.'}
        </p>
      </div>

      <div className="mt-auto flex flex-col gap-3 pt-8">
        {failed && (
          <p role="alert" className="text-sm text-urgent-fg">
            That didn&apos;t save. Check your connection and try again.
          </p>
        )}
        <Button type="submit" disabled={!canSave}>
          {saving ? 'Adding…' : 'Add to pantry'}
        </Button>
        <Button variant="secondary" onClick={onScanAgain}>
          Scan another barcode
        </Button>
      </div>
    </form>
  )
}

// Scan → Barcode: one packaged item from its barcode.
export default function ScanBarcode() {
  const [hasCamera] = useState(cameraSupported)
  const [code, setCode] = useState(null) // the barcode being looked up or shown
  const [product, setProduct] = useState(null)
  const [lookupFailed, setLookupFailed] = useState(false)
  // The newest lookup wins: Scan another can start a new one before the last comes back.
  const lookups = useRef(0)

  const lookUp = useCallback(async (next) => {
    const run = ++lookups.current
    setCode(next)
    setProduct(null)
    setLookupFailed(false)
    try {
      const found = await api.lookupProduct(next)
      if (run === lookups.current) setProduct(found)
    } catch (err) {
      if (run === lookups.current && !(err instanceof AuthError)) setLookupFailed(true)
    }
  }, [])

  function scanAgain() {
    lookups.current += 1
    setCode(null)
    setProduct(null)
    setLookupFailed(false)
  }

  let body
  if (product) {
    body = (
      <ProductForm
        key={product.code}
        product={product}
        onScanAgain={scanAgain}
        onRetry={() => lookUp(product.code)}
      />
    )
  } else if (lookupFailed) {
    body = (
      <div role="alert" className="flex flex-1 flex-col text-sm">
        <p className="text-urgent-fg">
          We couldn&apos;t look up barcode {code}. Check your connection.
        </p>
        <div className="mt-auto flex flex-col gap-3 pt-8">
          <Button onClick={() => lookUp(code)}>Try again</Button>
          <Button variant="secondary" onClick={scanAgain}>
            Scan another barcode
          </Button>
        </div>
      </div>
    )
  } else if (code) {
    body = (
      <p role="status" className="text-sm text-ink-muted">
        Looking up barcode {code}…
      </p>
    )
  } else {
    body = (
      <>
        {hasCamera ? (
          <BarcodeCamera onCode={lookUp} />
        ) : (
          <p className="text-sm text-ink-muted">
            This browser can&apos;t open the camera here. Type the number under the barcode.
          </p>
        )}
        <TypeCode onCode={lookUp} />
      </>
    )
  }

  return (
    <Screen>
      <BackLink />
      <ScanModeSwitch />
      <PageHeader
        title="Add by barcode"
        subtitle="Scan one packaged item to add it, with its size and a best-before estimate."
      />
      {body}
    </Screen>
  )
}
