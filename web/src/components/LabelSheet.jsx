import BottomSheet from './BottomSheet'
import Button from './Button'
import { candidates, foodName } from '../lib/foodCandidates'

/**
 * What's in this box? Opens when the user taps a box on a checked haul photo. Lists the foods it
 * most likely is, then every other food, and a way to say it isn't any food on the list (the box
 * is removed, so the photo teaches the detector there's nothing there).
 *
 * `target` is { label, alternatives, isNew } for the tapped box, or null when closed.
 */
export default function LabelSheet({ target, onPick, onRemove, onClose }) {
  if (!target) return null
  const { label, alternatives = [], isNew } = target
  const { likely, rest } = candidates(label, alternatives)

  return (
    <BottomSheet open onClose={onClose} labelledBy="label-sheet-title">
      <h2 id="label-sheet-title" className="text-lg font-semibold">
        What is this?
      </h2>
      <p className="mt-1 text-sm text-ink-muted">
        {label
          ? `${isNew ? 'You chose' : 'The detector said'} ${foodName(label)}.`
          : 'Pick the food in the box you drew.'}
      </p>

      <div className="mt-4 flex max-h-[45vh] flex-col gap-2 overflow-y-auto">
        {label && (
          <button
            type="button"
            className="rounded-row border-2 border-primary bg-primary-soft px-3.5 py-3 text-left text-[15px] font-semibold"
            onClick={() => onPick(label)}
          >
            {foodName(label)} is right
          </button>
        )}
        {likely.length > 0 && (
          <ul aria-label="Most likely" className="flex flex-col gap-2">
            {likely.map((food) => (
              <li key={food}>
                <button
                  type="button"
                  className="w-full rounded-row border border-line bg-surface px-3.5 py-3 text-left text-[15px]"
                  onClick={() => onPick(food)}
                >
                  {foodName(food)}
                </button>
              </li>
            ))}
          </ul>
        )}
        <label className="flex flex-col gap-1 text-sm text-ink-muted">
          {likely.length > 0 || label ? 'Something else' : 'Food'}
          <select
            className="rounded-row border border-line bg-surface px-3 py-3 text-[15px] text-ink"
            value=""
            onChange={(e) => e.target.value && onPick(e.target.value)}
          >
            <option value="">Choose a food…</option>
            {rest.map((food) => (
              <option key={food} value={food}>
                {foodName(food)}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="mt-4 flex flex-col gap-2">
        <Button variant="secondary" className="text-urgent-fg!" onClick={onRemove}>
          {isNew ? 'Remove this box' : 'Wrong: not a food on the list'}
        </Button>
        <p className="text-xs text-ink-muted">
          {isNew
            ? 'Removes the box you drew.'
            : 'Removes the box, so it isn’t added and the detector learns nothing is there.'}
        </p>
      </div>
    </BottomSheet>
  )
}
