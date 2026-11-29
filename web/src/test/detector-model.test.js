// The committed grocery detector (web/public/models), which the deployed site serves. Updated with
// `npm run update:detector -- <best.pt>`; these catch a model the app can't use before it ships.
import { existsSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { FOOD_LABELS } from '../data/haulFoods'

const models = join(__dirname, '..', '..', 'public', 'models')

describe('the committed grocery detector', () => {
  it('is there, model and class names together', () => {
    expect(existsSync(join(models, 'grocery.onnx'))).toBe(true)
    expect(existsSync(join(models, 'grocery.labels.json'))).toBe(true)
    // A real YOLO26n export is about 10 MB; a few bytes means a Git LFS pointer or a bad copy.
    expect(statSync(join(models, 'grocery.onnx')).size).toBeGreaterThan(1_000_000)
  })

  it('only knows foods the app can add', () => {
    const labels = JSON.parse(readFileSync(join(models, 'grocery.labels.json'), 'utf8'))
    expect(labels.length).toBeGreaterThan(0)
    expect(labels.filter((label) => !FOOD_LABELS.has(label))).toEqual([])
  })
})
