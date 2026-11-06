import { Link } from 'react-router'

// 00 Splash
export default function Splash() {
  return (
    <Link
      to="/"
      className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-primary px-8 text-center text-white"
    >
      <img src="/logo.svg" alt="" className="size-48 rounded-[40px]" />
      <h1 className="text-5xl font-bold">Pantry Pilot</h1>
      <p className="text-base text-white/85">Your co-pilot for using food before it spoils</p>
      <span className="mt-2 text-sm text-white/70">Tap to start</span>
    </Link>
  )
}
