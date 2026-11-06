import { Link } from 'react-router'
import { LogoMarkReversed } from '../components/Brand'

// 00 Splash (start_url of the installed app). Tapping anywhere goes to Home.
export default function Splash() {
  return (
    <Link
      to="/app"
      className="flex min-h-dvh flex-col items-center justify-center bg-primary px-8 text-center text-white"
    >
      <LogoMarkReversed width={220} />
      <h1 className="mt-5 font-display text-[44px] leading-tight font-semibold">Pantry Pilot</h1>
      <p className="mt-5 text-base text-on-primary-muted">
        Your co-pilot for using food before it spoils
      </p>
      <span className="mt-5 text-[13px] text-on-primary-subtle">Tap to start</span>
    </Link>
  )
}
