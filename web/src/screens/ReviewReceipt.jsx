import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import { api, isoDate } from '../api/client'
import BottomSheet from '../components/BottomSheet'
import Button from '../components/Button'
import ItemRow from '../components/ItemRow'
import { BackLink, PageHeader, Screen, SectionTitle } from '../components/Screen'
import { receiptResult } from '../data/mock'
import { formatAmount } from '../lib/amount'
import { detectFile } from '../lib/detector'
import { countChanges, countFoods, countLabel } from '../lib/produceCount'
import { daysUntil, expiryLabel, expiryVariant, formatShortDate } from '../lib/expiry'
import { resolveScan } from '../lib/receiptScan'
import { setPantryItems } from '../lib/usePantry'

const inputClass =
  'w-full rounded-button border border-line bg-surface px-4 py-3 text-base text-ink placeholder:text-ink-muted focus:border-primary focus:outline-none'

const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1)
const plural = (n, one, many) => (n === 1 ? one : many)

/** A line whose code wasn't found and that the user hasn't named yet. It can't be added. */
const needsName = (line) => line.review === 'name' && !line.named
const UNKNOWN_ITEM = 'Unknown item' // what the API calls a line it couldn't name at all

function lineDisplay(line, purchasedOn) {
  if (line.removed)
    return { note: "Won't be added", chip: { variant: 'neutral', label: 'Left off' } }
  if (needsName(line)) return { note: line.note, chip: { variant: 'neutral', label: 'Name it' } }
  if (line.review === 'date' && !line.dated)
    return { note: line.note, chip: { variant: 'urgent', label: 'Add date' } }

  const where = capitalize(line.storage)
  if (!line.bestBefore) {
    const when = purchasedOn ? 'best-before estimated when added' : 'no best-before yet'
    return { note: `${where} · ${when}`, chip: { variant: 'neutral', label: expiryLabel(null) } }
  }
  const days = daysUntil(line.bestBefore)
  const amount = formatAmount(line.quantity, line.unit)
  return {
    note: [
      where,
      amount,
      `${line.dated ? 'best-before' : 'est. best-before'} ${formatShortDate(line.bestBefore)}`,
    ]
      .filter(Boolean)
      .join(' · '),
    chip: { variant: expiryVariant(days), label: expiryLabel(days) },
  }
}

function lookSummary(lines) {
  const toName = lines.filter((l) => needsName(l) && !l.removed).length
  const spoilFast = lines.filter((l) => l.review === 'date' && !l.dated && !l.removed).length
  const parts = []
  // A name to check is a guess from the receipt's short name, or one that couldn't be read.
  if (toName) {
    parts.push(
      plural(toName, '1 name to check', `${toName} names to check`) + '. Tap one to confirm it.',
    )
  }
  if (spoilFast) {
    parts.push(
      plural(spoilFast, '1 item spoils', `${spoilFast} items spoil`) +
        ' fast. Tap it to add the package date.',
    )
  }
  return { count: toName + spoilFast, detail: parts.join(' ') }
}

/** "YYYY-MM-DD" from a date input as a local Date (new Date("YYYY-MM-DD") would be UTC). */
function fromInput(value) {
  if (!value) return null
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day)
}

const DAY_MS = 24 * 60 * 60 * 1000
const shiftDays = (date, days) =>
  date && new Date(date.getFullYear(), date.getMonth(), date.getDate() + days)

/** Rename a line, set its best-before (the package date beats an estimate), or leave it off. */
function EditLineSheet({ line, onSave, onToggleRemoved, onClose }) {
  // A guessed name ("Vienna sausages") starts filled in, so confirming it is just Save.
  const [name, setName] = useState(line.name === UNKNOWN_ITEM ? '' : line.name)
  const [bestBefore, setBestBefore] = useState(() => isoDate(line.bestBefore) ?? '')
  const dateChanged = bestBefore !== (isoDate(line.bestBefore) ?? '')

  function submit(e) {
    e.preventDefault()
    if (name.trim()) onSave(name.trim(), dateChanged ? fromInput(bestBefore) : undefined)
  }

  return (
    <BottomSheet open onClose={onClose} labelledBy="edit-line-title">
      <h2 id="edit-line-title" className="text-2xl font-bold">
        {needsName(line) ? 'Name this item' : 'Edit item'}
      </h2>
      {line.upc && <p className="mt-1 text-sm text-ink-muted">Code {line.upc} on the receipt</p>}
      <form onSubmit={submit} className="mt-4 flex flex-col gap-3">
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          Name
          <input
            autoFocus
            value={name}
            placeholder="e.g. Oat milk"
            onChange={(e) => setName(e.target.value)}
            className={inputClass}
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          Best before
          <input
            type="date"
            value={bestBefore}
            onChange={(e) => setBestBefore(e.target.value)}
            className={inputClass}
          />
          <span className="font-normal text-ink-muted">
            {line.review === 'date'
              ? 'Use the date on the package if it has one.'
              : 'Our estimate. Change it if the package says otherwise.'}
          </span>
        </label>
        <Button type="submit" disabled={!name.trim()}>
          Save
        </Button>
        <Button variant="secondary" onClick={onToggleRemoved}>
          {line.removed ? 'Add it back' : "Don't add this item"}
        </Button>
      </form>
    </BottomSheet>
  )
}

const listNames = (names) =>
  names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`

/**
 * Produce on the receipt is a weight (1.2 kg of bananas), but it's used by the piece. One photo of
 * it, counted by the grocery detector (or Gemini when the detector finds nothing), turns each
 * food it shows into a count. Foods the photo doesn't show keep their weight.
 */
function CountProduce({ lines, onCount }) {
  const input = useRef(null)
  const [counting, setCounting] = useState(false)
  const [result, setResult] = useState(null) // what the last photo found, for the user

  async function count(e) {
    const file = e.target.files?.[0]
    e.target.value = '' // so the same photo can be picked again
    if (!file) return
    setCounting(true)
    setResult(null)
    let { detections } = await detectFile(file)
    if (detections.length === 0) detections = await api.identifyHaul(file).catch(() => [])
    const changes = countChanges(lines, countFoods(detections))
    const counted = lines.filter((line) => changes[line.id])
    onCount(changes)
    setCounting(false)
    setResult(
      counted.length === 0
        ? "We couldn't spot any of them in that photo, so their weights are kept."
        : `Counted ${listNames(
            counted.map((line) => {
              const n = changes[line.id].quantity
              // "1 tomato", not "1 tomatoes": one piece takes the food's own singular name.
              const what = n === 1 ? countLabel(line).replace(/_/g, ' ') : line.name.toLowerCase()
              return `${n} ${what}`
            }),
          )}.` +
            (counted.length < lines.length
              ? ` Not in the photo, so kept by weight: ${listNames(
                  lines.filter((line) => !changes[line.id]).map((line) => line.name.toLowerCase()),
                )}.`
              : ''),
    )
  }

  return (
    <div className="mb-4 rounded-card bg-surface p-4 text-sm">
      <p className="font-semibold">Count your produce</p>
      <p className="mt-1 text-ink-muted">
        The receipt gives {listNames(lines.map((line) => line.name.toLowerCase()))} by weight. Take
        one photo of {plural(lines.length, 'it', 'them')} and we&apos;ll save how many you bought
        instead.
      </p>
      {result && (
        <p role="status" className="mt-2">
          {result}
        </p>
      )}
      <input
        ref={input}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        aria-label="Produce photo"
        onChange={count}
      />
      <Button
        variant="secondary"
        className="mt-3"
        onClick={() => input.current?.click()}
        disabled={counting}
      >
        {counting ? 'Counting…' : result ? 'Take another photo' : 'Count with a photo'}
      </Button>
    </div>
  )
}

// 03 Review receipt
// The receipt comes from the scan banner or the scan screen (router state), or from a "receipt
// ready" push (?scan=<id>). Opened any other way it shows the sample receipt, which can't be saved.
export default function ReviewReceipt() {
  const { state } = useLocation()
  const [params] = useSearchParams()
  const pushedId = state?.receipt ? null : params.get('scan')
  const [pushed, setPushed] = useState(null) // the scan, or 'missing'

  useEffect(() => {
    if (!pushedId) return
    const request = { live: true }
    api
      .getReceiptScan(pushedId)
      .then(
        (scan) =>
          request.live && setPushed(scan.status === 'ready' && scan.receipt ? scan : 'missing'),
      )
      .catch(() => request.live && setPushed('missing'))
    return () => {
      request.live = false
    }
  }, [pushedId])

  if (state?.receipt) return <ReviewLines receipt={state.receipt} scanId={state.scanId} />
  if (pushedId && !pushed) {
    return (
      <Screen>
        <BackLink to="/app" />
        <PageHeader title="Review receipt" subtitle="Loading your receipt…" />
      </Screen>
    )
  }
  if (pushed && pushed !== 'missing') {
    return <ReviewLines key={pushed.id} receipt={pushed.receipt} scanId={pushed.id} />
  }
  return <ReviewLines receipt={{ ...receiptResult, sample: true }} />
}

function ReviewLines({ receipt, scanId }) {
  const navigate = useNavigate()
  const [lines, setLines] = useState(() => [...receipt.needsReview, ...receipt.matched])
  const [editingId, setEditingId] = useState(null)
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  // The date printed on the receipt when the reader found it; otherwise the scan day.
  const [purchasedOn, setPurchasedOn] = useState(receipt.purchasedOn)
  const [today] = useState(() => isoDate(new Date()))
  // The reader didn't find the date, so it's the scan day: say so until the user picks one.
  const dateGuessed = !receipt.dateRead && !receipt.sample && purchasedOn === receipt.purchasedOn

  const reviewIds = new Set(receipt.needsReview.map((line) => line.id))
  const toAdd = lines.filter((line) => !line.removed && !needsName(line))
  const unnamed = lines.filter((line) => needsName(line) && !line.removed).length
  const look = lookSummary(lines)
  const editing = lines.find((line) => line.id === editingId)
  const countable = receipt.sample ? [] : lines.filter((line) => countLabel(line))

  // The receipt's own item count, when the reader found it, shows if lines were missed.
  const missed =
    receipt.itemsPrinted > receipt.itemsRead ? receipt.itemsPrinted - receipt.itemsRead : 0
  const read = missed
    ? `${receipt.itemsRead} of ${receipt.itemsPrinted} items read`
    : `${receipt.itemsRead} items read`
  const subtitle = [receipt.store, read].filter(Boolean).join(' · ')

  /** A photo's counts: { lineId: { quantity, unit, counted } } for the lines it counted. */
  function applyCounts(changes) {
    setLines((current) =>
      current.map((line) => (changes[line.id] ? { ...line, ...changes[line.id] } : line)),
    )
  }

  function updateLine(id, changes) {
    setLines((current) => current.map((line) => (line.id === id ? { ...line, ...changes } : line)))
    setEditingId(null)
  }

  /** `bestBefore` is undefined when the date wasn't touched, null when it was cleared. */
  function save(line, name, bestBefore) {
    const changes = { name, named: true, removed: false }
    if (bestBefore !== undefined) {
      // The user's date (the package's, usually) is kept as it is, whatever the purchase date.
      Object.assign(changes, { bestBefore, dated: bestBefore !== null })
    } else if (name !== line.name && purchasedOn && !line.dated) {
      // A new name can mean a different food, so let the API estimate its date again.
      changes.bestBefore = null
    }
    updateLine(line.id, changes)
  }

  /** Estimates count from the purchase date, so moving it moves them (not dates the user set). */
  function changePurchaseDate(value) {
    const next = fromInput(value)
    if (!next || !purchasedOn) return
    const days = Math.round((next - purchasedOn) / DAY_MS)
    setPurchasedOn(next)
    setLines((current) =>
      current.map((line) =>
        line.dated ? line : { ...line, bestBefore: shiftDays(line.bestBefore, days) },
      ),
    )
  }

  async function addToPantry() {
    if (saving || receipt.sample || toAdd.length === 0) return
    setSaving(true)
    setFailed(false)
    try {
      const saved = await api.addPantryItems(
        toAdd.map((line) => ({
          name: line.name,
          storage: line.storage,
          bestBefore: line.bestBefore,
          source: line.source,
          upc: line.upc,
          purchasedOn,
          note: purchasedOn ? `bought ${formatShortDate(purchasedOn)}` : '',
          // A weighed line's amount (896 g), or how many a produce photo counted (6). The API
          // wants both or neither.
          ...(line.quantity != null && line.unit
            ? { quantity: line.quantity, unit: line.unit }
            : {}),
        })),
      )
      // Keep the shared pantry in step. If it hasn't loaded yet, the Pantry screen loads it.
      setPantryItems((current) => (current ? [...current, ...saved] : current))
      // Saved: the scan banner (here and on the user's other devices) can go.
      if (scanId) resolveScan(scanId)
      // Replace this screen so going back can't add the same receipt twice.
      navigate('/app/pantry', { replace: true })
    } catch {
      setFailed(true)
      setSaving(false)
    }
  }

  const row = (line) => {
    const { note, chip } = lineDisplay(line, purchasedOn)
    return (
      <li key={line.id} className={line.removed ? 'opacity-50' : undefined}>
        <ItemRow name={line.name} note={note} chip={chip} onClick={() => setEditingId(line.id)} />
      </li>
    )
  }
  const reviewLines = lines.filter((line) => reviewIds.has(line.id))
  const matchedLines = lines.filter((line) => !reviewIds.has(line.id))

  return (
    <Screen>
      <BackLink to="/app/scan" />
      <PageHeader title="Review receipt" subtitle={subtitle} />

      {purchasedOn && (
        <label className="mb-4 flex items-center justify-between gap-3 rounded-card bg-surface px-4 py-3 text-sm">
          <span>
            <span className="block font-semibold">Bought on</span>
            <span className="text-ink-muted">
              {dateGuessed
                ? "We couldn't read the date on the receipt, so it's set to today. Change it if you shopped earlier."
                : 'Best-before estimates count from this day.'}
            </span>
          </span>
          <input
            type="date"
            value={isoDate(purchasedOn)}
            max={today}
            onChange={(e) => changePurchaseDate(e.target.value)}
            className="rounded-button border border-line bg-canvas px-3 py-2 text-base text-ink focus:border-primary focus:outline-none"
          />
        </label>
      )}

      {receipt.sample && (
        <div role="status" className="mb-4 rounded-card bg-neutral-bg p-4 text-sm">
          <p className="font-semibold">This is a sample receipt</p>
          <p className="mt-1 text-ink-muted">
            We couldn&apos;t read a receipt just now, so these items are an example and won&apos;t
            be added. Try the photo again.
          </p>
        </div>
      )}

      {missed > 0 && !receipt.sample && (
        <div role="status" className="mb-4 rounded-card bg-neutral-bg p-4 text-sm">
          <p className="font-semibold">
            {plural(missed, '1 item', `${missed} items`)} on the receipt
            {plural(missed, " wasn't", " weren't")} read
          </p>
          <p className="mt-1 text-ink-muted">
            The receipt lists {receipt.itemsPrinted}. A flat, sharp photo of the whole receipt reads
            best.
          </p>
        </div>
      )}

      {countable.length > 0 && <CountProduce lines={countable} onCount={applyCounts} />}

      {look.count > 0 && (
        <div className="rounded-card bg-soon-bg p-4">
          <p className="font-semibold">
            {look.count} {plural(look.count, 'item needs', 'items need')} a quick look
          </p>
          <p className="mt-1 text-sm text-ink-muted">{look.detail}</p>
        </div>
      )}

      {reviewLines.length > 0 && (
        <>
          <SectionTitle>Needs a look</SectionTitle>
          <ul className="flex flex-col gap-2">{reviewLines.map(row)}</ul>
        </>
      )}

      {matchedLines.length > 0 && (
        <>
          <SectionTitle>Matched by UPC ({matchedLines.length})</SectionTitle>
          <ul className="flex flex-col gap-2">{matchedLines.map(row)}</ul>
        </>
      )}

      <div className="mt-auto flex flex-col gap-3 pt-8">
        {unnamed > 0 && !receipt.sample && (
          <p className="text-sm text-ink-muted">
            {plural(
              unnamed,
              "1 item without a name won't",
              `${unnamed} items without a name won't`,
            )}{' '}
            be added. Tap it to name it.
          </p>
        )}
        {failed && (
          <p role="alert" className="text-sm text-urgent-fg">
            That didn&apos;t save. Check your connection and try again.
          </p>
        )}
        <Button onClick={addToPantry} disabled={saving || receipt.sample || toAdd.length === 0}>
          {saving
            ? 'Adding…'
            : `Add ${toAdd.length} ${plural(toAdd.length, 'item', 'items')} to pantry`}
        </Button>
      </div>

      {editing && (
        <EditLineSheet
          key={editing.id}
          line={editing}
          onSave={(name, bestBefore) => save(editing, name, bestBefore)}
          onToggleRemoved={() => updateLine(editing.id, { removed: !editing.removed })}
          onClose={() => setEditingId(null)}
        />
      )}
    </Screen>
  )
}
