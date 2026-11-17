/* global self, clients */
// Push handlers, loaded into the generated Workbox service worker with importScripts
// (workbox.importScripts in vite.config.js). The daily job (api/app/notify.py) sends
// { title, body, tag, url, count } when food is past its best-before date.

self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data ? event.data.text() : '' }
  }
  const title = data.title || 'Pantry Pilot'
  const shown = self.registration.showNotification(title, {
    body: data.body || 'Some food is past its best-before date.',
    tag: data.tag || 'pantry-pilot',
    renotify: true,
    icon: '/brand/pwa-192x192.png',
    badge: '/brand/pwa-64x64.png',
    data: { url: data.url || '/app?check=expired' },
  })
  // The number on the installed app's icon, like ExpiredFoodPrompt sets while the app is open.
  const badge =
    typeof data.count === 'number' && self.navigator.setAppBadge
      ? self.navigator.setAppBadge(data.count).catch(() => {})
      : Promise.resolve()
  event.waitUntil(Promise.all([shown, badge]))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(
    event.notification.data?.url || '/app?check=expired',
    self.location.origin,
  ).href
  event.waitUntil(openApp(url))
})

async function openApp(url) {
  const windows = await clients.matchAll({ type: 'window', includeUncontrolled: true })
  // Reuse an open Pantry Pilot window. ?check=expired makes the app show the past best-before
  // prompt (ExpiredFoodPrompt.jsx), even if Later was picked before.
  const open = windows.find((w) => new URL(w.url).origin === self.location.origin)
  if (!open) return clients.openWindow(url)
  await open.focus()
  return open.url === url ? open : open.navigate(url)
}
