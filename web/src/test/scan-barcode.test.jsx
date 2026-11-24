import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { isoDate } from '../api/client'
import { checkDigitOk, expandUpcE, productCode } from '../lib/barcode'
import { addDays } from '../lib/expiry'
import { routes } from '../routes'

const MILK = '068700122002' // UPC-A as the camera reads it
const LOOKED_UP = '0068700122002' // as the API looks it up

const estimates = {
  fridge: isoDate(addDays(7)),
  freezer: isoDate(addDays(90)),
  pantry: isoDate(addDays(1)),
}

/** What GET /products/{code} sends back (see mock.productLookup). */
const milk = {
  code: LOOKED_UP,
  found: true,
  unavailable: false,
  name: '3.25% homogenized milk',
  brand: 'Dairyland',
  quantity: 2000,
  unit: 'ml',
  storage: 'fridge',
  bestBefore: estimates.fridge,
  estimates,
}

const unknown = {
  code: '5000112637922',
  found: false,
  unavailable: false,
  name: '',
  brand: '',
  quantity: null,
  unit: null,
  storage: 'pantry',
  bestBefore: estimates.pantry,
  estimates,
}

// The browser's BarcodeDetector (Chrome has one; tests stand one in). lib/barcode.js uses it
// when it reads EAN-13, so the ZXing ponyfill is never loaded in tests.
const read = vi.hoisted(() => ({ detect: null }))
class FakeBarcodeDetector {
  static getSupportedFormats = async () => ['ean_13', 'upc_a', 'ean_8', 'upc_e', 'qr_code']
  detect(source) {
    return read.detect(source)
  }
}

function stubApi({ product = milk, failLookup = 0, products = null } = {}) {
  let failures = failLookup
  const answers = products ? [...products] : null
  const fetchMock = vi.fn(async (url, options = {}) => {
    if (url.includes('/products/')) {
      if (failures > 0) {
        failures -= 1
        return new Response('{}', { status: 500 })
      }
      return Response.json(answers ? answers.shift() : product)
    }
    if (url.endsWith('/pantry') && options.method === 'POST') {
      const body = JSON.parse(options.body)
      return Response.json(
        { ...body, id: 'saved-1', freezerDays: null, thawed: false },
        {
          status: 201,
        },
      )
    }
    if (url.endsWith('/pantry')) return Response.json([])
    return Response.json({})
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const savedBody = (fetchMock) => {
  const call = fetchMock.mock.calls.find(
    ([url, options]) => url.endsWith('/pantry') && options?.method === 'POST',
  )
  return call && JSON.parse(call[1].body)
}

async function openScreen() {
  const router = createMemoryRouter(routes, { initialEntries: ['/app', '/app/scan/barcode'] })
  render(<RouterProvider router={router} />)
  await screen.findByRole('heading', { level: 1, name: 'Add by barcode' })
  return router
}

beforeEach(() => {
  const stream = { getTracks: () => [{ stop: vi.fn() }] }
  vi.stubGlobal('navigator', {
    ...navigator,
    mediaDevices: { getUserMedia: vi.fn(async () => stream) },
  })
  vi.stubGlobal('BarcodeDetector', FakeBarcodeDetector)
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(4)
  read.detect = vi.fn(async () => [{ rawValue: MILK, format: 'upc_a' }])
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Add by barcode', () => {
  it('is the third mode of the Scan switch', async () => {
    stubApi()
    await openScreen()
    const switcher = screen.getByRole('navigation', { name: 'What to scan' })
    expect(within(switcher).getByRole('link', { name: 'Barcode' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('scans a barcode, fills in the product and adds it to the pantry', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    const router = await openScreen()

    expect(await screen.findByLabelText('Name')).toHaveValue('3.25% homogenized milk')
    expect(fetchMock).toHaveBeenCalledWith(`/api/products/${MILK}`, expect.anything())
    expect(screen.getByText(`Barcode ${LOOKED_UP} · Dairyland`)).toBeInTheDocument()
    expect(screen.getByLabelText('Quantity')).toHaveValue(2000)
    expect(screen.getByLabelText('Best before')).toHaveValue(estimates.fridge)
    expect(screen.getByRole('button', { name: /Fridge/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/best-before guidance/)).toBeInTheDocument()

    // Another storage brings its own estimate.
    await user.click(screen.getByRole('button', { name: 'Freezer' }))
    expect(screen.getByLabelText('Best before')).toHaveValue(estimates.freezer)

    await user.clear(screen.getByLabelText('Quantity'))
    await user.type(screen.getByLabelText('Quantity'), '1000')
    await user.click(screen.getByRole('button', { name: 'Add to pantry' }))

    await screen.findByRole('heading', { level: 1, name: 'Pantry' })
    expect(savedBody(fetchMock)).toEqual({
      name: '3.25% homogenized milk',
      storage: 'freezer',
      bestBefore: estimates.freezer,
      source: 'upc',
      upc: LOOKED_UP,
      purchasedOn: isoDate(addDays(0)),
      note: 'Dairyland',
      quantity: 1000,
      unit: 'ml',
    })
    // Replaced, so Back can't add it twice.
    expect(router.state.historyAction).toBe('REPLACE')
  })

  it('keeps a date the user typed when the storage changes', async () => {
    const user = userEvent.setup()
    stubApi()
    await openScreen()
    const date = await screen.findByLabelText('Best before')
    await user.clear(date)
    await user.type(date, '2030-01-15')
    await user.click(screen.getByRole('button', { name: 'Pantry' }))
    expect(date).toHaveValue('2030-01-15')
  })

  it('lets the user type the name of a product Open Food Facts does not know', async () => {
    const user = userEvent.setup()
    read.detect.mockResolvedValue([{ rawValue: unknown.code, format: 'ean_13' }])
    const fetchMock = stubApi({ product: unknown })
    await openScreen()

    expect(await screen.findByText(/couldn't find barcode 5000112637922/)).toBeInTheDocument()
    const add = screen.getByRole('button', { name: 'Add to pantry' })
    expect(add).toBeDisabled()
    await user.type(screen.getByLabelText('Name'), 'Shortbread')
    await user.click(add)

    await screen.findByRole('heading', { level: 1, name: 'Pantry' })
    expect(savedBody(fetchMock)).toMatchObject({
      name: 'Shortbread',
      storage: 'pantry',
      upc: unknown.code,
      note: '',
      quantity: null,
      unit: null,
    })
  })

  it('says when the product database did not answer, and tries again', async () => {
    const user = userEvent.setup()
    stubApi({ products: [{ ...milk, ...unknown, code: LOOKED_UP, unavailable: true }, milk] })
    await openScreen()

    expect(await screen.findByText(/didn't answer for barcode/)).toBeInTheDocument()
    expect(screen.queryByText(/couldn't find/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(screen.getByLabelText('Name')).toHaveValue('3.25% homogenized milk'))
  })

  it('ignores a misread until the same code is read twice', async () => {
    read.detect
      .mockResolvedValueOnce([{ rawValue: '068700122003', format: 'upc_a' }]) // bad check digit
      .mockResolvedValueOnce([{ rawValue: 'https://example.com', format: 'qr_code' }])
      .mockResolvedValueOnce([{ rawValue: MILK, format: 'upc_a' }])
    const fetchMock = stubApi()
    await openScreen()
    await screen.findByLabelText('Name')
    const lookups = fetchMock.mock.calls.filter(([url]) => url.includes('/products/'))
    expect(lookups.map(([url]) => url)).toEqual([`/api/products/${MILK}`])
    expect(read.detect.mock.calls.length).toBeGreaterThanOrEqual(4)
  })

  it('takes a typed barcode when the camera is blocked', async () => {
    const user = userEvent.setup()
    const denied = Object.assign(new Error('denied'), { name: 'NotAllowedError' })
    navigator.mediaDevices.getUserMedia.mockRejectedValue(denied)
    stubApi()
    await openScreen()

    expect(await screen.findByRole('alert')).toHaveTextContent('Camera access is blocked')
    const lookUp = screen.getByRole('button', { name: 'Look up' })
    await user.type(screen.getByLabelText('Or type the barcode number'), '06870012200')
    expect(lookUp).toBeDisabled()
    await user.type(screen.getByLabelText('Or type the barcode number'), '2')
    await user.click(lookUp)
    expect(await screen.findByLabelText('Name')).toHaveValue('3.25% homogenized milk')
  })

  it('offers Try again when the lookup fails, and Scan another to start over', async () => {
    const user = userEvent.setup()
    stubApi({ failLookup: 1 })
    await openScreen()

    expect(await screen.findByRole('alert')).toHaveTextContent(`couldn't look up barcode ${MILK}`)
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByLabelText('Name')).toHaveValue('3.25% homogenized milk')

    read.detect.mockResolvedValue([])
    await user.click(screen.getByRole('button', { name: 'Scan another barcode' }))
    expect(await screen.findByLabelText('Live camera')).toBeInTheDocument()
  })

  it('shows an error and keeps the form when saving fails', async () => {
    const user = userEvent.setup()
    const fetchMock = stubApi()
    await openScreen()
    await screen.findByLabelText('Name')
    fetchMock.mockImplementation(async () => new Response('{}', { status: 500 }))
    await user.click(screen.getByRole('button', { name: 'Add to pantry' }))
    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    await waitFor(() => expect(screen.getByRole('button', { name: 'Add to pantry' })).toBeEnabled())
  })
})

describe('barcode numbers', () => {
  it('checks GS1 check digits', () => {
    expect(checkDigitOk('068700122002')).toBe(true) // UPC-A
    expect(checkDigitOk('4006381333931')).toBe(true) // EAN-13
    expect(checkDigitOk('96385074')).toBe(true) // EAN-8
    expect(checkDigitOk('4006381333932')).toBe(false)
    expect(checkDigitOk('abc')).toBe(false)
  })

  it('expands UPC-E to UPC-A', () => {
    expect(expandUpcE('04252614')).toBe('042100005264')
    expect(checkDigitOk(expandUpcE('04252614'))).toBe(true)
    expect(expandUpcE('23456789')).toBeNull() // UPC-E starts with number system 0 or 1
  })

  it('turns what the reader found into a code to look up', () => {
    expect(productCode({ rawValue: MILK, format: 'upc_a' })).toBe(MILK)
    expect(productCode({ rawValue: '04252614', format: 'upc_e' })).toBe('042100005264')
    expect(productCode({ rawValue: '068700122003', format: 'upc_a' })).toBeNull()
    expect(productCode({ rawValue: 'hello', format: 'qr_code' })).toBeNull()
  })
})
