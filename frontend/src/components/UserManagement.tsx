import { useEffect, useState } from 'react'
import { API_BASE_URL, csrfToken } from '../services/api'

type User = { user_id: string; full_name: string; email: string | null; username: string | null; role: string; active: boolean; created_at: string; last_login_at: string | null }
async function request(path: string, method = 'GET', body?: object) {
  const response = await fetch(`${API_BASE_URL}/api/auth/${path}`, { method, credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken() }, body: body ? JSON.stringify(body) : undefined })
  const data = await response.json()
  if (!response.ok) throw new Error(data.detail ?? `HTTP ${response.status}`)
  return data
}
export default function UserManagement() {
  const [users, setUsers] = useState<User[]>([])
  const [name, setName] = useState(''), [email, setEmail] = useState('')
  const [currentPassword, setCurrentPassword] = useState(''), [nextPassword, setNextPassword] = useState('')
  const [error, setError] = useState(''), [events, setEvents] = useState<{ event_id: string; event_type: string; timestamp: string; result: string }[]>([])
  const load = async () => { const [a, b] = await Promise.all([request('users'), request('audit?limit=30')]); setUsers(a.users); setEvents(b.events) }
  useEffect(() => { void load().catch(e => setError(String(e))) }, [])
  const act = async (operation: () => Promise<unknown>) => { try { setError(''); await operation(); await load() } catch (e) { setError(e instanceof Error ? e.message : 'Request failed') } }
  return <section className="panel space-y-5"><h2>User management</h2><p>Verified visitors register as read-only viewers when public registration is enabled. Administrators can also add viewer accounts here.</p>
    <form onSubmit={e => { e.preventDefault(); void act(async () => { await request('users', 'POST', { full_name: name, email, role: 'VIEWER' }); setName(''); setEmail('') }) }} className="flex flex-wrap gap-3">
      <label>Full name<input required minLength={2} value={name} onChange={e => setName(e.target.value)} /></label><label>Email<input required type="email" value={email} onChange={e => setEmail(e.target.value)} /></label>
      <button className="btn-primary">Create viewer</button></form>
    {error && <p role="alert" className="text-rose-300">{error}</p>}
    <ul className="space-y-2">{users.map(user => <li key={user.user_id} className="flex flex-wrap items-center gap-3 border-t border-slate-700 pt-2"><span>{user.full_name} ({user.email ?? user.username})</span><span>{user.role}</span><span>{user.active ? 'Active' : 'Inactive'}</span>{user.role === 'VIEWER' && <button className="btn-secondary" onClick={() => void act(() => request(`users/${user.user_id}`, 'PATCH', { active: !user.active }))}>{user.active ? 'Deactivate' : 'Activate'}</button>}<button className="btn-secondary" onClick={() => void act(() => request(`users/${user.user_id}/revoke-sessions`, 'POST'))}>Revoke sessions</button><span>Created: {user.created_at}</span><span>Last login: {user.last_login_at ?? 'Never'}</span></li>)}</ul>
    <h3>Security audit</h3><ul className="text-sm text-slate-300">{events.map(event => <li key={event.event_id}>{event.timestamp} · {event.event_type} · {event.result}</li>)}</ul>
    <form onSubmit={e => { e.preventDefault(); void act(async () => { await request('admin/change-password', 'POST', { current_password: currentPassword, new_password: nextPassword }); setCurrentPassword(''); setNextPassword(''); window.dispatchEvent(new Event('edgegraph:session-expired')) }) }} className="space-y-2"><h3>Change administrator password</h3><label className="block">Current password<input type="password" autoComplete="current-password" required value={currentPassword} onChange={e => setCurrentPassword(e.target.value)} /></label><label className="block">New password<input type="password" autoComplete="new-password" minLength={15} required value={nextPassword} onChange={e => setNextPassword(e.target.value)} /></label><button className="btn-secondary">Change password and sign out</button></form>
  </section>
}
