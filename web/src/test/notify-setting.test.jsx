import { readFileSync } from 'node:fs'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import NotifySetting from '../components/NotifySetting'

const KEY =
  'BO2HiMJ7A3DNASz751V9B1RvbKHS7w4KyEdtn30wzcNMJTVMp0XTn9inBWaTTzJVfn3xXhUtsbIdLy3hyhBXgRE'
const ENDPOINT = 'https://push.example.test/device-1'
const json = (body, status = 200) => new Response(JSON.stringify(body), { status })

/** A browser with a service worker and push. `permission` is Notification.permission. */
function fakeBrowser({ permission = 'default', answer = 'granted', subscribed = false } = {}) {
  let subscription = subscribed ? makeSubscription() : null
  function makeSubscription() {
    return {
      endpoint: ENDPOINT,
      options: {},
      toJSON: () => ({ endpoint: ENDPOINT, keys: { p256dh: 'p', auth: 'a' } }),
      unsubscribe: vi.fn(async () => {
        subscription = null
        return true
      }),
    }
  }
  const pushManager = {
    getSubscription: vi.fn(async () => subscription),
    subscribe: vi.fn(async () => (subscription = makeSubscription())),
  }
  const Notification = {
    permission,
    requestPermission: vi.fn(async () => (Notification.permission = answer)),
  }
  vi.stubGlobal('Notification', Notification)
  vi.stubGlobal('PushManager', function PushManager() {})
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: { getRegistration: async () => ({ pushManager }) },
  })
  const fetchMock = vi.fn(async (url, options = {}) => {
    if (url.endsWith('/me/push/key')) return json({ publicKey: KEY })
    if (url.endsWith('/me/push')) return new Response(null, { status: 204 })
    return json({ detail: options.method }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
  return { Notification, pushManager, fetchMock }
}

const pushCalls = (fetchMock, method) =>
  fetchMock.mock.calls.filter(
    ([url, options]) => url.endsWith('/me/push') && options?.method === method,
  )

let userAgent
beforeEach(() => {
  userAgent = vi.spyOn(navigator, 'userAgent', 'get')
  userAgent.mockReturnValue('Mozilla/5.0 (Linux; Android 15) Chrome')
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  delete navigator.serviceWorker
})

describe('Notify me', () => {
  it('asks for permission on tap, subscribes with the server key and saves the device', async () => {
    const { Notification, pushManager, fetchMock } = fakeBrowser()
    render(<NotifySetting />)
    const toggle = await screen.findByRole('switch', { name: 'Notify me' })
    await waitFor(() => expect(toggle).toBeEnabled())
    expect(toggle).not.toBeChecked()
    expect(Notification.requestPermission).not.toHaveBeenCalled()

    await userEvent.click(toggle)

    await waitFor(() => expect(toggle).toBeChecked())
    expect(Notification.requestPermission).toHaveBeenCalledOnce()
    const [{ userVisibleOnly, applicationServerKey }] = pushManager.subscribe.mock.calls[0]
    expect(userVisibleOnly).toBe(true)
    expect(applicationServerKey).toHaveLength(65)
    const [[, saved]] = pushCalls(fetchMock, 'POST')
    expect(JSON.parse(saved.body)).toEqual({ endpoint: ENDPOINT, keys: { p256dh: 'p', auth: 'a' } })
  })

  it('stays off when the user says no', async () => {
    const { pushManager, fetchMock } = fakeBrowser({ answer: 'denied' })
    render(<NotifySetting />)
    const toggle = await screen.findByRole('switch', { name: 'Notify me' })
    await waitFor(() => expect(toggle).toBeEnabled())

    await userEvent.click(toggle)

    expect(await screen.findByText(/Notifications are blocked/)).toBeInTheDocument()
    expect(toggle).not.toBeChecked()
    expect(pushManager.subscribe).not.toHaveBeenCalled()
    expect(pushCalls(fetchMock, 'POST')).toHaveLength(0)
  })

  it('turns off: removes the device from the API and unsubscribes', async () => {
    const { fetchMock } = fakeBrowser({ permission: 'granted', subscribed: true })
    render(<NotifySetting />)
    const toggle = await screen.findByRole('switch', { name: 'Notify me' })
    await waitFor(() => expect(toggle).toBeChecked())

    await userEvent.click(toggle)

    await waitFor(() => expect(toggle).not.toBeChecked())
    const [[, removed]] = pushCalls(fetchMock, 'DELETE')
    expect(JSON.parse(removed.body)).toEqual({ endpoint: ENDPOINT })
  })

  it('shows an error when the server has no push set up', async () => {
    const { fetchMock } = fakeBrowser()
    fetchMock.mockImplementation(async () => json({ detail: 'off' }, 503))
    render(<NotifySetting />)
    const toggle = await screen.findByRole('switch', { name: 'Notify me' })
    await waitFor(() => expect(toggle).toBeEnabled())

    await userEvent.click(toggle)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("That didn't work")
    expect(alert).toHaveTextContent('Getting the key from the API failed')
    expect(toggle).not.toBeChecked()
  })

  it('on iPhone outside the installed app, explains Add to Home Screen instead', async () => {
    fakeBrowser()
    userAgent.mockReturnValue('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari')
    render(<NotifySetting />)

    expect(await screen.findByText(/add Pantry Pilot to your Home Screen/)).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Notify me' })).toBeDisabled()
  })

  it('on a first visit, waits for the service worker to finish registering', async () => {
    vi.stubEnv('DEV', false)
    const { pushManager } = fakeBrowser()
    let registered
    navigator.serviceWorker.getRegistration = async () => undefined
    navigator.serviceWorker.ready = new Promise((resolve) => (registered = resolve))
    render(<NotifySetting />)
    const toggle = await screen.findByRole('switch', { name: 'Notify me' })
    expect(toggle).toBeDisabled()

    registered({ pushManager })

    await waitFor(() => expect(toggle).toBeEnabled())
  })

  it('on the dev server, says to use the built app', async () => {
    fakeBrowser()
    navigator.serviceWorker.getRegistration = async () => undefined
    render(<NotifySetting />)

    expect(await screen.findByText(/npm run build, then npm run preview/)).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Notify me' })).toBeDisabled()
  })

  it('is disabled in a browser with no service workers', async () => {
    fakeBrowser()
    delete navigator.serviceWorker
    render(<NotifySetting />)

    expect(await screen.findByText(/can't show notifications/)).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Notify me' })).toBeDisabled()
  })
})

describe('service worker push handlers (public/push-sw.js)', () => {
  function loadWorker() {
    const handlers = {}
    const self = {
      addEventListener: (type, fn) => (handlers[type] = fn),
      registration: { showNotification: vi.fn(async () => {}) },
      navigator: { setAppBadge: vi.fn(async () => {}) },
      location: { origin: 'https://pantry.test' },
    }
    const clients = { matchAll: vi.fn(async () => []), openWindow: vi.fn(async () => null) }
    const code = readFileSync('public/push-sw.js', 'utf8') // vitest runs from web/
    new Function('self', 'clients', code)(self, clients)
    return { handlers, self, clients }
  }

  const fire = async (handler, event) => {
    let done
    handler({ ...event, waitUntil: (promise) => (done = promise) })
    await done
  }

  it('shows the notification from the payload and badges the app icon', async () => {
    const { handlers, self } = loadWorker()
    const payload = { title: '2 items are past best-before', body: 'Milk and Eggs.', count: 2 }

    await fire(handlers.push, { data: { json: () => payload } })

    expect(self.registration.showNotification).toHaveBeenCalledWith(
      '2 items are past best-before',
      expect.objectContaining({
        body: 'Milk and Eggs.',
        data: { url: '/app?check=expired' },
      }),
    )
    expect(self.navigator.setAppBadge).toHaveBeenCalledWith(2)
  })

  it('a tap opens the app at the past best-before prompt, or focuses the open window', async () => {
    const { handlers, clients } = loadWorker()
    const notification = { close: vi.fn(), data: { url: '/app?check=expired' } }

    await fire(handlers.notificationclick, { notification })
    expect(notification.close).toHaveBeenCalled()
    expect(clients.openWindow).toHaveBeenCalledWith('https://pantry.test/app?check=expired')

    const open = {
      url: 'https://pantry.test/app/pantry',
      focus: vi.fn(async () => open),
      navigate: vi.fn(async () => open),
    }
    clients.matchAll.mockResolvedValue([open])
    await fire(handlers.notificationclick, { notification })
    expect(open.focus).toHaveBeenCalled()
    expect(open.navigate).toHaveBeenCalledWith('https://pantry.test/app?check=expired')
  })
})
