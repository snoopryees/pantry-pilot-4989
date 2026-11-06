import QRCode from 'qrcode'
import { useEffect, useState } from 'react'

/**
 * Real, scannable QR code in the Figma "QR code placeholder" style (ink modules on a white
 * rounded tile). Defaults to this site's app URL, so it points wherever the site is deployed.
 */
export default function QrCode({ url, size = 132, className = '' }) {
  const [svg, setSvg] = useState('')
  const target = url ?? `${window.location.origin}/app/welcome`

  useEffect(() => {
    let cancelled = false
    QRCode.toString(target, {
      type: 'svg',
      margin: 0,
      errorCorrectionLevel: 'M',
      color: { dark: '#1a1d1a', light: '#ffffff' },
    }).then((s) => !cancelled && setSvg(s))
    return () => {
      cancelled = true
    }
  }, [target])

  return (
    <div
      role="img"
      aria-label={`QR code to open ${target}`}
      className={`shrink-0 rounded-xl bg-white [&>svg]:size-full ${className}`}
      style={{ width: size, height: size, padding: size * 0.1 }}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  )
}
