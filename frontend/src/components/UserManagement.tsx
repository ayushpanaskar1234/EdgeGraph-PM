import { useEffect, useRef, useState } from 'react'
import { API_BASE_URL, csrfToken } from '../services/api'
import { useModalFocus } from './ui/useModalFocus'
import StatusBadge from './ui/StatusBadge'

type User = { user_id: string; full_name: string; email: string | null; username: string | null; role: string; active: boolean; created_at: string; last_login_at: string | null }
type AuditEvent = { event_id: string; event_type: string; timestamp: string; result: string }
type RetentionPreview = { retention_days: number; cutoff: string; eligible_count: number; deletion_performed: boolean }
type AccountAction = { user: User; kind: 'activate' | 'deactivate' | 'revoke' }

async function request(path: string, method = 'GET', body?: object) {
  const response = await fetch(`${API_BASE_URL}/api/auth/${path}`, { method, credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken() }, body: body ? JSON.stringify(body) : undefined })
  const data = await response.json()
  if (response.status === 401) window.dispatchEvent(new Event('edgegraph:session-expired'))
  if (!response.ok) throw new Error(data.detail ?? `HTTP ${response.status}`)
  return data
}

function formatTime(value: string | null) {
  if (!value) return 'Never'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unavailable'
  return date.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short' })
}

export default function UserManagement({ mode = 'users' }: { mode?: 'users' | 'audit' }) {
  const [users, setUsers] = useState<User[]>([])
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [name, setName] = useState(''), [email, setEmail] = useState('')
  const [currentPassword, setCurrentPassword] = useState(''), [nextPassword, setNextPassword] = useState(''), [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const [auditSearch, setAuditSearch] = useState(''), [auditResult, setAuditResult] = useState('')
  const [preview, setPreview] = useState<RetentionPreview | null>(null)
  const [confirmOwnSessions, setConfirmOwnSessions] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [menuUserId, setMenuUserId] = useState<string | null>(null)
  const [pending, setPending] = useState<AccountAction | null>(null)
  const createDialog = useRef<HTMLDivElement>(null)
  const confirmDialog = useRef<HTMLDivElement>(null)
  const actionTrigger = useRef<HTMLElement | null>(null)
  useModalFocus(createOpen, createDialog, () => { if (!busy) setCreateOpen(false) })
  useModalFocus(pending !== null, confirmDialog, () => { if (!busy) setPending(null) }, actionTrigger)
  useModalFocus(confirmOwnSessions, confirmDialog, () => { if (!busy) setConfirmOwnSessions(false) }, actionTrigger)

  const load = async () => { const [a, b] = await Promise.all([request('users'), request('audit?limit=30')]); setUsers(a.users); setEvents(b.events) }
  useEffect(() => { void load().catch(reason => setError(reason instanceof Error ? reason.message : 'Account data unavailable')) }, [])
  useEffect(() => { if (mode === 'audit') void request('audit/retention-preview').then(setPreview).catch(reason => setError(reason instanceof Error ? reason.message : 'Retention preview unavailable')) }, [mode])
  useEffect(() => {
    if (!menuUserId) return
    document.querySelector<HTMLButtonElement>('[role="menu"] [role="menuitem"]')?.focus()
    const closeOutside = (event: PointerEvent) => { if (!(event.target as Element).closest('[data-account-menu]')) setMenuUserId(null) }
    document.addEventListener('pointerdown', closeOutside)
    return () => document.removeEventListener('pointerdown', closeOutside)
  }, [menuUserId])
  const act = async (operation: () => Promise<unknown>) => {
    setBusy(true); setError('')
    try { await operation(); await load(); return true }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Request failed'); return false }
    finally { setBusy(false) }
  }
  const confirmAction = async () => {
    if (!pending || busy) return
    const { user, kind } = pending
    const success = await act(() => kind === 'revoke'
      ? request(`users/${user.user_id}/revoke-sessions`, 'POST')
      : request(`users/${user.user_id}`, 'PATCH', { active: kind === 'activate' }))
    if (success) setPending(null)
  }
  const openAction = (user: User, kind: AccountAction['kind']) => { setMenuUserId(null); setPending({ user, kind }) }
  const createViewer = async () => {
    const success = await act(() => request('users', 'POST', { full_name: name, email, role: 'VIEWER' }))
    if (success) { setName(''); setEmail(''); setCreateOpen(false) }
  }

  return <section className="panel space-y-5"><h2>{mode === 'users' ? 'User management' : 'Security'}</h2>
    {mode === 'users' && <p>Verified visitors register as read-only viewers when public registration is enabled. Administrators can also add viewer accounts here.</p>}
    {error && <p role="alert" className="state-message" data-kind="error">{error}</p>}
    {mode === 'users' && <>
      <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}>Create viewer</button>
      <div className="table-scroll"><table className="w-full min-w-[760px] text-left text-xs"><thead><tr>{['Name', 'Email / username', 'Role', 'Status', 'Created', 'Last login', 'Actions'].map(label => <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead><tbody>
        {users.map(user => <tr key={user.user_id} className="border-t border-slate-700"><td className="p-2 font-semibold">{user.full_name}</td><td className="p-2">{user.email ?? user.username ?? '—'}</td><td className="p-2"><StatusBadge status={user.role} tone={user.role === 'ADMIN' ? 'history' : 'neutral'} /></td><td className="p-2"><StatusBadge status={user.active ? 'ACTIVE' : 'INACTIVE'} tone={user.active ? 'good' : 'neutral'} /></td><td className="p-2 whitespace-nowrap">{formatTime(user.created_at)}</td><td className="p-2 whitespace-nowrap">{formatTime(user.last_login_at)}</td><td className="p-2"><div className="account-menu" data-account-menu><button type="button" className="btn-secondary" aria-haspopup="menu" aria-expanded={menuUserId === user.user_id} aria-label={`Actions for ${user.full_name}`} onClick={event => { actionTrigger.current = event.currentTarget; setMenuUserId(current => current === user.user_id ? null : user.user_id) }}>Actions ▾</button>
          {menuUserId === user.user_id && <div role="menu" aria-label={`Actions for ${user.full_name}`} className="account-menu-list" onKeyDown={event => {
            if (event.key === 'Escape') { event.preventDefault(); setMenuUserId(null); actionTrigger.current?.focus() }
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); const items = [...event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')]; const index = items.indexOf(document.activeElement as HTMLButtonElement); items[(index + (event.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus() }
          }}>
            {user.role === 'VIEWER' && <button type="button" role="menuitem" onClick={() => openAction(user, user.active ? 'deactivate' : 'activate')}>{user.active ? 'Deactivate account' : 'Activate account'}</button>}
            <button type="button" role="menuitem" onClick={() => openAction(user, 'revoke')}>Revoke sessions</button>
          </div>}</div></td></tr>)}
      </tbody></table></div>
      <form onSubmit={event => { event.preventDefault(); if (nextPassword !== confirmPassword) { setError('New passwords do not match'); return } void act(async () => { await request('admin/change-password', 'POST', { current_password: currentPassword, new_password: nextPassword }); setCurrentPassword(''); setNextPassword(''); setConfirmPassword(''); window.dispatchEvent(new Event('edgegraph:session-expired')) }) }} className="space-y-2"><h3>Change administrator password</h3><label className="block">Current password<input type="password" autoComplete="current-password" required value={currentPassword} onChange={event => setCurrentPassword(event.target.value)} /></label><label className="block">New password<input type="password" autoComplete="new-password" minLength={15} required value={nextPassword} onChange={event => setNextPassword(event.target.value)} /></label><label className="block">Confirm new password<input type="password" autoComplete="new-password" minLength={15} required value={confirmPassword} onChange={event => setConfirmPassword(event.target.value)} /></label><button className="btn-secondary" disabled={busy}>Change password and sign out</button></form>
    </>}
    {mode === 'audit' && <><p>Active sessions: use the action below to sign out all of your current sessions. Your next action will require a new login.</p><button type="button" className="btn-secondary" onClick={event => { actionTrigger.current = event.currentTarget; setConfirmOwnSessions(true) }}>Sign out all my sessions</button><p className="text-sm text-slate-400">Audit retention: {preview ? `${preview.retention_days} days. ${preview.eligible_count} records older than ${formatTime(preview.cutoff)} are eligible for a future cleanup. No records were deleted.` : 'Loading preview…'}</p><p className="text-sm text-slate-400">Latest 30 audit events. Filters apply to these loaded records.</p><div className="flex flex-wrap gap-3 text-sm"><label>Search event <input type="search" value={auditSearch} onChange={event => setAuditSearch(event.target.value)} placeholder="Event type" /></label><label>Result <select value={auditResult} onChange={event => setAuditResult(event.target.value)}><option value="">All</option><option value="SUCCESS">Success</option><option value="FAILED">Failed</option><option value="DENIED">Denied</option></select></label></div><div className="table-scroll max-h-[480px] overflow-y-auto"><table className="w-full min-w-[600px] text-left text-xs"><thead><tr><th className="p-2">Time</th><th className="p-2">Event</th><th className="p-2">Result</th></tr></thead><tbody>{events.filter(event => (!auditResult || event.result === auditResult) && event.event_type.toLowerCase().includes(auditSearch.toLowerCase())).map(event => <tr key={event.event_id}><td className="p-2 whitespace-nowrap">{formatTime(event.timestamp)}</td><td className="p-2">{event.event_type.replaceAll('_', ' ')}</td><td className="p-2"><StatusBadge status={event.result} /></td></tr>)}</tbody></table></div></>}
    {confirmOwnSessions && <div className="modal-backdrop" role="presentation"><div ref={confirmDialog} tabIndex={-1} className="modal-dialog" role="alertdialog" aria-modal="true" aria-labelledby="own-sessions-title"><h3 id="own-sessions-title">Sign out all sessions?</h3><p className="mt-3 text-sm">This signs you out on every device, including this one.</p><div className="mt-5 flex gap-2"><button type="button" className="btn-danger" disabled={busy} onClick={() => void act(async () => { await request('logout-all', 'POST'); window.dispatchEvent(new Event('edgegraph:session-expired')) })}>Sign out all</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => setConfirmOwnSessions(false)}>Cancel</button></div></div></div>}
    {createOpen && <div className="modal-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget && !busy) setCreateOpen(false) }}><div ref={createDialog} tabIndex={-1} className="modal-dialog" role="dialog" aria-modal="true" aria-labelledby="create-viewer-heading"><h3 id="create-viewer-heading">Create viewer account</h3><p className="mt-2 text-sm text-slate-400">This account has read-only access and signs in with email OTP.</p>{error && <p role="alert" className="state-message mt-3" data-kind="error">{error}</p>}<form onSubmit={event => { event.preventDefault(); void createViewer() }} className="mt-4 grid gap-3"><label>Full name<input className="mt-1 block w-full" required minLength={2} value={name} onChange={event => setName(event.target.value)} /></label><label>Email<input className="mt-1 block w-full" required type="email" value={email} onChange={event => setEmail(event.target.value)} /></label><div className="flex gap-2"><button className="btn-primary" disabled={busy}>Create viewer</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => setCreateOpen(false)}>Cancel</button></div></form></div></div>}
    {pending && <div className="modal-backdrop" role="presentation"><div ref={confirmDialog} tabIndex={-1} className="modal-dialog" role="alertdialog" aria-modal="true" aria-labelledby="account-action-title" aria-describedby="account-action-description"><h3 id="account-action-title">{pending.kind === 'revoke' ? 'Revoke sessions' : pending.kind === 'deactivate' ? 'Deactivate account' : 'Activate account'}</h3><p id="account-action-description" className="mt-3 text-sm text-slate-300">{pending.kind === 'revoke' ? `Sign out all current sessions for ${pending.user.full_name}?` : `${pending.kind === 'deactivate' ? 'Deactivate' : 'Activate'} ${pending.user.full_name}'s viewer account?`}</p>{error && <p role="alert" className="state-message mt-3" data-kind="error">{error}</p>}<div className="mt-5 flex flex-wrap gap-2"><button type="button" className={pending.kind === 'activate' ? 'btn-primary' : 'btn-danger'} disabled={busy} onClick={() => void confirmAction()}>{busy ? 'Saving…' : 'Confirm'}</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => setPending(null)}>Cancel</button></div></div></div>}
  </section>
}
