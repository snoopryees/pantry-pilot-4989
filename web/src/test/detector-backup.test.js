import { describe, expect, it, vi } from 'vitest'
import { detectWithBackup, DetectorUnavailable } from '../lib/detector'

const apple = { label: 'apple', confidence: 0.9 }
const eggs = { label: 'eggs', confidence: 0.6 }

/** A fake run(kind): each model either finds these foods or isn't set up. */
function models({ main, backup }) {
  const run = vi.fn(async (kind) => {
    const result = kind === 'main' ? main : backup
    if (result === 'missing') throw new DetectorUnavailable(`no ${kind} model`)
    return result
  })
  return run
}

describe('detectWithBackup', () => {
  it('uses the main model when it finds something, without running the backup', async () => {
    const run = models({ main: [apple], backup: [eggs] })

    expect(await detectWithBackup(run)).toEqual({ detections: [apple], model: 'main' })
    expect(run).toHaveBeenCalledTimes(1)
  })

  it('tries the backup when the main model finds nothing', async () => {
    const run = models({ main: [], backup: [eggs] })

    expect(await detectWithBackup(run)).toEqual({ detections: [eggs], model: 'backup' })
  })

  it('uses the backup when the main model is not set up', async () => {
    const run = models({ main: 'missing', backup: [eggs] })

    expect(await detectWithBackup(run)).toEqual({ detections: [eggs], model: 'backup' })
  })

  it('finds nothing, without an error, when the main ran and there is no backup', async () => {
    const run = models({ main: [], backup: 'missing' })

    expect(await detectWithBackup(run)).toEqual({ detections: [], model: 'main' })
  })

  it('is not set up when neither model is', async () => {
    const run = models({ main: 'missing', backup: 'missing' })

    await expect(detectWithBackup(run)).rejects.toThrow('no main model')
  })

  it('passes on a real error instead of hiding it behind the backup', async () => {
    const run = vi.fn(async () => {
      throw new Error('out of memory')
    })

    await expect(detectWithBackup(run)).rejects.toThrow('out of memory')
    expect(run).toHaveBeenCalledTimes(1)
  })
})
