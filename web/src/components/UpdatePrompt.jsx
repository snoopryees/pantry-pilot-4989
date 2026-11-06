import { useRegisterSW } from 'virtual:pwa-register/react'

/** Toast shown when a new service worker is waiting (registerType: 'prompt'). */
export default function UpdatePrompt() {
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    updateServiceWorker,
  } = useRegisterSW()

  if (!needRefresh) return null

  return (
    <div
      role="status"
      className="fixed inset-x-4 top-[max(env(safe-area-inset-top),16px)] z-40 mx-auto flex max-w-md items-center gap-3 rounded-card bg-ink p-4 text-sm text-white shadow-lg"
    >
      <span className="flex-1">A new version of Pantry Pilot is ready.</span>
      <button type="button" className="font-semibold" onClick={() => setNeedRefresh(false)}>
        Later
      </button>
      <button
        type="button"
        className="rounded-lg bg-primary px-3 py-1.5 font-semibold"
        onClick={() => updateServiceWorker(true)}
      >
        Reload
      </button>
    </div>
  )
}
