import { useState } from 'react'
import { MAX_CUSTOM_ALLERGIES, MAX_CUSTOM_ALLERGY_LENGTH } from '../data/preferences'
import Button from './Button'
import ToggleChip, { chipOn } from './ToggleChip'

const inputClass =
  'min-w-0 flex-1 rounded-button border border-line bg-surface px-4 py-3 text-base text-ink placeholder:text-ink-muted focus:border-primary focus:outline-none disabled:opacity-50'

const toggle = (list, value) =>
  list.includes(value) ? list.filter((v) => v !== value) : [...list, value]

/**
 * The chips for one section of SECTIONS (data/preferences.js). `value` is the whole preferences
 * object and `onChange` gets the whole updated object back.
 */
export default function PreferenceFields({ section, value, onChange }) {
  const selected = value[section.key]
  return (
    <div className="flex flex-col gap-5">
      <div role="group" aria-label={section.heading} className="flex flex-wrap gap-2">
        {section.options.map((option) => (
          <ToggleChip
            key={option.value}
            pressed={selected.includes(option.value)}
            onClick={() => onChange({ ...value, [section.key]: toggle(selected, option.value) })}
          >
            {option.label}
          </ToggleChip>
        ))}
      </div>
      {section.key === 'allergies' && <CustomAllergies value={value} onChange={onChange} />}
    </div>
  )
}

/** Free-text allergies that aren't in the list. The critic matches them as plain words. */
function CustomAllergies({ value, onChange }) {
  const [text, setText] = useState('')
  const list = value.customAllergies
  const full = list.length >= MAX_CUSTOM_ALLERGIES

  function add() {
    const name = text.trim().toLowerCase()
    if (!name || full) return
    setText('')
    if (!list.includes(name)) onChange({ ...value, customAllergies: [...list, name] })
  }

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor="other-allergy" className="text-sm font-medium">
        Something else?
      </label>
      <div className="flex gap-2">
        <input
          id="other-allergy"
          value={text}
          maxLength={MAX_CUSTOM_ALLERGY_LENGTH}
          disabled={full}
          placeholder="e.g. kiwi"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              add()
            }
          }}
          className={inputClass}
        />
        <Button
          variant="secondary"
          className="w-auto!"
          disabled={full || !text.trim()}
          onClick={add}
        >
          Add
        </Button>
      </div>
      {list.length > 0 && (
        <ul aria-label="Other allergies" className="flex flex-wrap gap-2">
          {list.map((name) => (
            <li key={name}>
              <button
                type="button"
                aria-label={`Remove ${name}`}
                className={chipOn}
                onClick={() =>
                  onChange({ ...value, customAllergies: list.filter((n) => n !== name) })
                }
              >
                {name}
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
