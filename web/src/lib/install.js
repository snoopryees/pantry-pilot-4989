import { useEffect, useState } from 'react'

// Chrome/Edge/Android fire `beforeinstallprompt` once per page load, so capture it as early as
// possible (this module is imported by main.jsx before React renders).
let deferredPrompt = null
const listeners = new Set()

if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault()
    deferredPrompt = e
    listeners.forEach((fn) => fn(true))
  })
  window.addEventListener('appinstalled', () => {
    deferredPrompt = null
    listeners.forEach((fn) => fn(false))
  })
}

/** True when running as an installed app (home screen / app drawer). */
export function isStandalone() {
  if (typeof window === 'undefined') return false
  return (
    window.matchMedia?.('(display-mode: standalone)').matches ||
    window.navigator.standalone === true
  )
}

/**
 * `canPrompt` is true when the browser offers a native install dialog (not on iOS Safari).
 * `install()` shows that dialog, or scrolls to the #install instructions when there isn't one.
 */
export function useInstallPrompt() {
  const [canPrompt, setCanPrompt] = useState(() => deferredPrompt !== null)

  useEffect(() => {
    listeners.add(setCanPrompt)
    return () => listeners.delete(setCanPrompt)
  }, [])

  async function install() {
    if (deferredPrompt) {
      deferredPrompt.prompt()
      await deferredPrompt.userChoice
      deferredPrompt = null
      setCanPrompt(false)
      return
    }
    document.getElementById('install')?.scrollIntoView({ behavior: 'smooth' })
  }

  return { canPrompt, install }
}
