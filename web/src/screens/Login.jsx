import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { LockupCompact } from '../components/Brand'
import Button from '../components/Button'
import { Screen } from '../components/Screen'
import { useAuth } from '../lib/authContext'
import { supabase } from '../lib/supabase'

const inputClass =
  'w-full rounded-button border border-line bg-surface px-4 py-3 text-base text-ink placeholder:text-ink-muted focus:border-primary focus:outline-none'

// Sign in or create an account with email and password (Supabase Auth).
export default function Login() {
  const { session, loading } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [mode, setMode] = useState('signIn')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const returnTo = location.state?.from?.pathname ?? '/app'
  const signingUp = mode === 'signUp'

  if (!loading && session) return <Navigate to={returnTo} replace />

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    const credentials = { email: email.trim(), password }
    const { data, error: authError } = signingUp
      ? await supabase.auth.signUp(credentials)
      : await supabase.auth.signInWithPassword(credentials)
    setBusy(false)

    if (authError) {
      setError(authError.message)
    } else if (data.session) {
      navigate(returnTo, { replace: true })
    } else {
      // Sign-up with "Confirm email" turned on in Supabase: no session until they click the link.
      setNotice('Check your email for a link to confirm your account, then sign in.')
      setMode('signIn')
    }
  }

  return (
    <Screen>
      <header className="mt-8 mb-6 flex flex-col items-start gap-3">
        <LockupCompact size={28} />
        <h1 className="text-[26px] leading-tight font-bold">
          {signingUp ? 'Create your account' : 'Sign in'}
        </h1>
        <p className="text-sm text-ink-muted">
          {signingUp
            ? 'Your pantry is saved to your account, so it follows you to any device.'
            : 'Welcome back. Sign in to see your pantry.'}
        </p>
      </header>

      {!supabase ? (
        <p role="alert" className="text-sm text-urgent-fg">
          Login isn&apos;t set up yet. Add VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY to
          web/.env.local, then restart the dev server.
        </p>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            Email
            <input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className={inputClass}
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            Password
            <input
              type="password"
              autoComplete={signingUp ? 'new-password' : 'current-password'}
              required
              minLength={signingUp ? 8 : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputClass}
            />
          </label>

          {error && (
            <p role="alert" className="text-sm text-urgent-fg">
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="text-sm text-ink-muted">
              {notice}
            </p>
          )}

          <Button type="submit" disabled={busy} className="mt-2">
            {signingUp ? 'Create account' : 'Sign in'}
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              setMode(signingUp ? 'signIn' : 'signUp')
              setError('')
            }}
          >
            {signingUp ? 'I already have an account' : 'Create an account'}
          </Button>
        </form>
      )}
    </Screen>
  )
}
