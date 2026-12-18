import { lazy, Suspense, useEffect, useRef, useState, type ClipboardEvent, type KeyboardEvent } from 'react'
import AuthScene from './components/AuthScene'
import { API_BASE_URL, csrfToken } from './services/api'
import './AuthApp.css'

const Dashboard = lazy(() => import('./pages/Dashboard'))
type User = { user_id: string; full_name: string; username: string | null; email: string | null; role: string; active: boolean; last_login_at: string | null }
type State = 'loading' | 'login' | 'code' | 'ready'
type Method = 'user' | 'admin'
class RateLimitError extends Error { constructor(message: string, readonly retryAfter: number) { super(message) } }

async function authRequest(path: string, body?: object) {
  const response = await fetch(`${API_BASE_URL}/api/auth/${path}`, { method: 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken() }, body: body ? JSON.stringify(body) : undefined })
  const data = await response.json()
  if (!response.ok) {
    const message = typeof data.detail === 'string' ? data.detail : `HTTP ${response.status}`
    if (response.status === 429) throw new RateLimitError(message, Number(response.headers.get('Retry-After')) || 60)
    throw new Error(message)
  }
  return data
}

function FormIcon({ name }: { name: 'mail' | 'user' | 'lock' | 'eye' | 'eye-off' | 'shield' }) {
  const lines = {
    mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m4 7 8 6 8-6" /></>,
    user: <><circle cx="12" cy="8" r="3" /><path d="M5 20a7 7 0 0 1 14 0" /></>,
    lock: <><rect x="5" y="10" width="14" height="11" rx="2" /><path d="M8 10V7a4 4 0 1 1 8 0v3" /></>,
    eye: <><path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12z" /><circle cx="12" cy="12" r="2.5" /></>,
    'eye-off': <><path d="M3 3 21 21M10 6.2A12 12 0 0 1 12 6c6 0 10 6 10 6a16 16 0 0 1-3.1 3.4M6.2 8.1A15 15 0 0 0 2 12s4 6 10 6a11 11 0 0 0 4-.8" /></>,
    shield: <><path d="m12 2 8 4v6c0 5-3.3 8-8 10-4.7-2-8-5-8-10V6z" /><path d="m9 12 2 2 4-4" /></>,
  }
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{lines[name]}</svg>
}

function OtpBoxes({ digits, onChange }: { digits: string[]; onChange: (next: string[]) => void }) {
  const refs = useRef<Array<HTMLInputElement | null>>([])
  const setDigits = (index: number, raw: string) => {
    const filtered = raw.replace(/\D/g, '').slice(0, 6)
    const next = [...digits]
    if (filtered.length > 1) filtered.split('').forEach((digit, position) => { if (index + position < 6) next[index + position] = digit })
    else next[index] = filtered
    onChange(next)
    if (filtered) refs.current[Math.min(5, index + filtered.length)]?.focus()
  }
  const paste = (event: ClipboardEvent<HTMLDivElement>) => {
    const value = event.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (!value) return
    event.preventDefault()
    onChange(Array.from({ length: 6 }, (_, index) => value[index] ?? ''))
    refs.current[Math.min(5, value.length)]?.focus()
  }
  const key = (event: KeyboardEvent<HTMLInputElement>, index: number) => {
    if (event.key === 'Backspace' && !digits[index] && index > 0) {
      const next = [...digits]; next[index - 1] = ''; onChange(next); refs.current[index - 1]?.focus()
    }
    if (event.key === 'ArrowLeft' && index > 0) refs.current[index - 1]?.focus()
    if (event.key === 'ArrowRight' && index < 5) refs.current[index + 1]?.focus()
  }
  return <fieldset className="auth-otp-field"><legend>Six-digit code</legend><div className="auth-otp-row" onPaste={paste}>{digits.map((digit, index) => <input key={index} ref={element => { refs.current[index] = element }} aria-label={`Digit ${index + 1} of 6`} inputMode="numeric" pattern="[0-9]*" autoComplete={index === 0 ? 'one-time-code' : 'off'} maxLength={index === 0 ? 6 : 1} value={digit} onChange={event => setDigits(index, event.target.value)} onKeyDown={event => key(event, index)} autoFocus={index === 0} />)}</div></fieldset>
}

export default function AuthApp() {
  const [state, setState] = useState<State>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [method, setMethod] = useState<Method>('user')
  const [email, setEmail] = useState(''), [username, setUsername] = useState(''), [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [digits, setDigits] = useState<string[]>(Array(6).fill(''))
  const [challenge, setChallenge] = useState('')
  const [error, setError] = useState(''), [notice, setNotice] = useState('')
  const [cooldownUntil, setCooldownUntil] = useState(0), [expiresAt, setExpiresAt] = useState(0), [clock, setClock] = useState(Date.now())
  const [rateLimitUntil, setRateLimitUntil] = useState(0)
  const [busy, setBusy] = useState(false)
  const [paused, setPaused] = useState(() => document.hidden)
  const inFlight = useRef(false)
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([])

  useEffect(() => {
    fetch(`${API_BASE_URL}/api/auth/me`, { credentials: 'include' }).then(async response => {
      if (!response.ok) throw new Error('Sign in required')
      const data = await response.json(); setUser(data.user); setState('ready')
    }).catch(() => setState('login'))
    const expired = () => { delete document.documentElement.dataset.userId; setUser(null); setState('login'); setError('Your session ended. Please sign in again.') }
    window.addEventListener('edgegraph:session-expired', expired)
    const visibility = () => setPaused(document.hidden)
    document.addEventListener('visibilitychange', visibility)
    return () => { window.removeEventListener('edgegraph:session-expired', expired); document.removeEventListener('visibilitychange', visibility) }
  }, [])
  useEffect(() => {
    const tick = () => setClock(Date.now())
    const timer = window.setInterval(() => { if (!document.hidden) tick() }, 1000)
    document.addEventListener('visibilitychange', tick)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', tick) }
  }, [])

  const run = async (operation: () => Promise<void>) => {
    if (inFlight.current) return
    inFlight.current = true; setBusy(true); setError('')
    try { await operation() }
    catch (reason) {
      if (reason instanceof RateLimitError) setRateLimitUntil(Date.now() + reason.retryAfter * 1000)
      setError(reason instanceof Error ? reason.message : 'Authentication failed. Please try again.')
    }
    finally { inFlight.current = false; setBusy(false) }
  }
  const send = (resend = false) => run(async () => {
    const data = await authRequest(resend ? 'resend-otp' : 'request-otp', { email })
    setChallenge(data.challenge_id); setDigits(Array(6).fill(''))
    setCooldownUntil(Date.now() + (data.cooldown_seconds ?? 60) * 1000); setExpiresAt(Date.now() + 300_000); setClock(Date.now())
    setNotice(data.message ?? 'If eligible, a code will be sent.'); setState('code')
  })
  const verify = () => run(async () => {
    const data = await authRequest('verify-otp', { challenge_id: challenge, code: digits.join('') })
    setNotice('Verification accepted. Opening dashboard.'); setUser(data.user); setState('ready')
  })
  const adminLogin = () => run(async () => {
    const data = await authRequest('admin/login', { username, password })
    setPassword(''); setNotice('Signed in. Opening dashboard.'); setUser(data.user); setState('ready')
  })
  const logout = async () => { await authRequest('logout'); delete document.documentElement.dataset.userId; setUser(null); setState('login'); setNotice('You have signed out.') }
  const switchMethod = (next: Method) => { setMethod(next); setState('login'); setError(''); setNotice(''); setDigits(Array(6).fill('')); setPassword('') }
  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>, next: Method) => {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); switchMethod(next); tabRefs.current[next === 'user' ? 0 : 1]?.focus() }
  }
  const cooldown = Math.max(0, Math.ceil((cooldownUntil - clock) / 1000))
  const retryIn = Math.max(0, Math.ceil((rateLimitUntil - clock) / 1000))
  const expiry = Math.max(0, Math.ceil((expiresAt - clock) / 1000))
  if (state === 'loading') return <main className="auth-loading" role="status"><span className="auth-spinner" />Checking secure access…</main>
  if (state === 'ready' && user) return <Suspense fallback={<main className="auth-loading" role="status"><span className="auth-spinner" />Opening dashboard…</main>}><Dashboard authUser={{ ...user, email: user.email ?? '' }} onLogout={logout} /></Suspense>
  return <main className="auth-page" data-paused={paused}><a className="auth-skip" href="#auth-form">Skip to sign in</a><AuthScene />
    <section className="auth-access" aria-label="Secure access"><div className="auth-access-aura" aria-hidden="true" /><div className="auth-card" id="auth-form">
      <div className="auth-security"><span><FormIcon name="shield" /></span> SECURE ACCESS <i aria-hidden="true" /></div>
      <div className="auth-card-heading"><p>WELCOME TO EDGEGRAPH-PM</p><h2>Access your workspace</h2><span>Choose your sign-in method to continue.</span></div>
      <div className="auth-tabs" role="tablist" aria-label="Login method"><span className="auth-tab-indicator" data-method={method} aria-hidden="true" />
        <button ref={element => { tabRefs.current[0] = element }} type="button" role="tab" id="auth-user-tab" aria-controls="auth-login-panel" aria-selected={method === 'user'} tabIndex={method === 'user' ? 0 : -1} onClick={() => switchMethod('user')} onKeyDown={event => onTabKey(event, 'admin')}><FormIcon name="mail" /> USER LOGIN</button>
        <button ref={element => { tabRefs.current[1] = element }} type="button" role="tab" id="auth-admin-tab" aria-controls="auth-login-panel" aria-selected={method === 'admin'} tabIndex={method === 'admin' ? 0 : -1} onClick={() => switchMethod('admin')} onKeyDown={event => onTabKey(event, 'user')}><FormIcon name="shield" /> ADMIN LOGIN</button>
      </div>
      <div role="tabpanel" id="auth-login-panel" aria-labelledby={method === 'admin' ? 'auth-admin-tab' : 'auth-user-tab'} className="auth-form-panel" key={method}>
        <p className="auth-access-description">{method === 'user' ? 'Read-only monitoring access with email verification.' : 'Authorized administrator access with username and password.'}</p>
        {method === 'admin' ? <form onSubmit={event => { event.preventDefault(); void adminLogin() }} className="auth-form">
          <label className="auth-field"><span>Username</span><span className="auth-input-wrap"><FormIcon name="user" /><input autoComplete="username" required value={username} onChange={event => setUsername(event.target.value)} placeholder="Enter your username" disabled={busy} /></span></label>
          <label className="auth-field"><span>Password</span><span className="auth-input-wrap"><FormIcon name="lock" /><input type={showPassword ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} placeholder="Enter your password" disabled={busy} /><button type="button" className="auth-visibility" aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword} onClick={() => setShowPassword(value => !value)}><FormIcon name={showPassword ? 'eye-off' : 'eye'} /></button></span></label>
          {error && <p className="auth-error" role="alert"><span aria-hidden="true">!</span>{error}{retryIn > 0 && ` Retry in ${retryIn}s.`}</p>}
          <button className="auth-primary" disabled={busy || retryIn > 0}>{busy && <span className="auth-spinner" aria-hidden="true" />}{busy ? 'Signing in…' : 'Sign In'}<span aria-hidden="true">→</span></button>
        </form> : <form onSubmit={event => { event.preventDefault(); void (state === 'code' ? verify() : send()) }} className="auth-form">
          <label className="auth-field"><span>Email address</span><span className="auth-input-wrap"><FormIcon name="mail" /><input type="email" autoComplete="email" required value={email} onChange={event => setEmail(event.target.value)} placeholder="you@example.com" disabled={busy || state === 'code'} /></span></label>
          {state === 'code' && <div className="auth-code-step"><OtpBoxes digits={digits} onChange={setDigits} /><div className="auth-code-meta"><span>Code expires in <strong>{Math.floor(expiry / 60)}:{String(expiry % 60).padStart(2, '0')}</strong></span><button type="button" onClick={() => { setState('login'); setDigits(Array(6).fill('')); setNotice(''); setError('') }} disabled={busy}>Change email</button></div><div className="auth-resend"><button type="button" disabled={busy || cooldown > 0} onClick={() => void send(true)}>Resend code</button><span aria-live="polite">{cooldown > 0 ? `Available in ${cooldown}s` : 'You can request a new code.'}</span></div></div>}
          {error && <p className="auth-error" role="alert"><span aria-hidden="true">!</span>{error}{retryIn > 0 && ` Retry in ${retryIn}s.`}</p>}
          {notice && <p className="auth-notice" role="status">{notice}</p>}
          <button className="auth-primary" disabled={busy || retryIn > 0 || (state === 'code' && digits.some(digit => !digit))}>{busy && <span className="auth-spinner" aria-hidden="true" />}{busy ? 'Please wait…' : state === 'code' ? 'Verify and Sign In' : 'Send Verification Code'}<span aria-hidden="true">→</span></button>
        </form>}
      </div>
      <div className="auth-card-footer"><span className="auth-footer-mark" />Protected workspace access <span>·</span> EdgeGraph-PM academic prototype</div>
    </div><p className="auth-access-note">Illustrative visuals on this page do not represent live machine data.</p></section>
  </main>
}
