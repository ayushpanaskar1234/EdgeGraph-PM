import { useEffect, useState } from 'react'
import Dashboard from './pages/Dashboard'
import { API_BASE_URL, csrfToken } from './services/api'

type User = { user_id: string; full_name: string; email: string; role: string; active: boolean; last_login_at: string | null }
type State = 'loading' | 'login' | 'code' | 'ready'
async function authRequest(path: string, body?: object, method = 'POST') {
  const response = await fetch(`${API_BASE_URL}/api/auth/${path}`, { method, credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken() }, body: body ? JSON.stringify(body) : undefined })
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `HTTP ${response.status}`)
  return data
}

export default function AuthApp() {
  const [state, setState] = useState<State>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [email, setEmail] = useState('')
  const [method, setMethod] = useState<'user' | 'admin'>('user')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [code, setCode] = useState('')
  const [challenge, setChallenge] = useState('')
  const [remember, setRemember] = useState(false)
  const [error, setError] = useState('')
  const [until, setUntil] = useState(0)
  const [remaining, setRemaining] = useState(0)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    fetch(`${API_BASE_URL}/api/auth/me`, { credentials: 'include' }).then(async r => {
      if (!r.ok) throw new Error('Sign in required')
      const data = await r.json(); setUser(data.user); setState('ready')
    }).catch(() => setState('login'))
    const expired = () => { setUser(null); setState('login') }
    window.addEventListener('edgegraph:session-expired', expired)
    return () => window.removeEventListener('edgegraph:session-expired', expired)
  }, [])
  useEffect(() => { const timer = window.setInterval(() => setRemaining(Math.max(0, Math.ceil((until - Date.now()) / 1000))), 1000); return () => clearInterval(timer) }, [until])
  const send = async (resend = false) => {
    setBusy(true); setError('')
    try { const data = await authRequest(resend ? 'resend-otp' : 'request-otp', { email }); setChallenge(data.challenge_id); setCode(''); setUntil(Date.now() + 60000); setState('code') }
    catch (err) { setError(err instanceof Error ? err.message : 'Request failed') }
    finally { setBusy(false) }
  }
  const verify = async () => {
    setBusy(true); setError('')
    try { const data = await authRequest('verify-otp', { challenge_id: challenge, code, remember_me: remember }); setUser(data.user); setState('ready') }
    catch (err) { setError(err instanceof Error ? err.message : 'Verification failed') }
    finally { setBusy(false) }
  }
  const adminLogin = async () => {
    setBusy(true); setError('')
    try { const data = await authRequest('admin/login', { username, password, remember_me: remember }); setPassword(''); setUser(data.user); setState('ready') }
    catch (err) { setError(err instanceof Error ? err.message : 'Sign-in failed') }
    finally { setBusy(false) }
  }
  const logout = async () => { try { await authRequest('logout') } finally { setUser(null); setState('login') } }
  if (state === 'loading') return <main className="min-h-screen bg-slate-950 p-8 text-slate-100" role="status">Checking authentication…</main>
  if (state === 'ready' && user) return <Dashboard authUser={user} onLogout={logout} />
  return <main className="min-h-screen bg-slate-950 text-slate-100 grid lg:grid-cols-2">
    <section className="p-10 lg:p-20 bg-slate-900"><h1 className="text-3xl font-bold text-cyan-300">EdgeGraph-PM</h1><p className="mt-2 text-slate-300">Academic Monitoring Prototype</p><h2 className="mt-16 text-2xl">Machine condition monitoring</h2><ul className="mt-6 space-y-3 text-slate-300"><li>Vibration analysis</li><li>AI anomaly detection</li><li>Graph dependency analysis</li><li>Real-time notifications</li></ul></section>
    <section className="p-10 lg:p-20 flex items-center"><div className="w-full max-w-md space-y-5"><h2 className="text-2xl font-semibold">Welcome</h2>
      <div role="tablist" aria-label="Login method" className="flex gap-2"><button type="button" role="tab" aria-selected={method === 'user'} onClick={() => { setMethod('user'); setState('login'); setError('') }} className="rounded border border-cyan-500 px-4 py-2 text-cyan-200">USER LOGIN</button><button type="button" role="tab" aria-selected={method === 'admin'} onClick={() => { setMethod('admin'); setState('login'); setError('') }} className="rounded border border-cyan-500 px-4 py-2 text-cyan-200">ADMIN LOGIN</button></div>
      <p className="text-slate-300">{method === 'user' ? 'Email verification grants read-only dashboard access.' : 'Administrators sign in with a username and password.'}</p>
      {method === 'admin' ? <form onSubmit={e => { e.preventDefault(); void adminLogin() }} className="space-y-4">
        <label className="block">Username<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} className="mt-1 w-full rounded border border-slate-500 bg-slate-800 p-3 text-white focus:outline-cyan-300" /></label>
        <label className="block">Password<input type={showPassword ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} className="mt-1 w-full rounded border border-slate-500 bg-slate-800 p-3 text-white focus:outline-cyan-300" /></label>
        <button type="button" onClick={() => setShowPassword(v => !v)} className="text-cyan-300">{showPassword ? 'Hide password' : 'Show password'}</button><label className="flex gap-2"><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} /> Remember me</label>
        {error && <p role="alert" className="text-rose-300">{error}</p>}<button disabled={busy} className="w-full rounded bg-cyan-500 p-3 font-semibold text-slate-950 disabled:opacity-50">Sign In</button>
      </form> : <form onSubmit={e => { e.preventDefault(); void (state === 'code' ? verify() : send()) }} className="space-y-4">
        <label className="block">Email address<input type="email" autoComplete="email" required value={email} disabled={state === 'code'} onChange={e => setEmail(e.target.value)} className="mt-1 w-full rounded border border-slate-500 bg-slate-800 p-3 text-white focus:outline-cyan-300" /></label>
        {state === 'code' && <><label className="block">Six-digit code<input autoFocus inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}" required value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} className="mt-1 w-full rounded border border-slate-500 bg-slate-800 p-3 tracking-widest text-white focus:outline-cyan-300" /></label><label className="flex gap-2"><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} /> Remember me</label><p className="text-sm text-slate-300">Code expires after five minutes.</p></>}
        {error && <p role="alert" className="text-rose-300">{error}</p>}
        <button disabled={busy} className="w-full rounded bg-cyan-500 p-3 font-semibold text-slate-950 disabled:opacity-50">{state === 'code' ? 'Verify and Sign In' : 'Send verification code'}</button>
      </form>}
      {method === 'user' && state === 'code' && <div className="flex gap-4 text-sm"><button disabled={busy || remaining > 0} onClick={() => void send(true)} className="text-cyan-300 disabled:text-slate-500">Resend {remaining > 0 ? `(${remaining}s)` : ''}</button><button onClick={() => { setState('login'); setCode(''); setError('') }} className="text-cyan-300">Change email</button></div>}
    </div></section>
  </main>
}
