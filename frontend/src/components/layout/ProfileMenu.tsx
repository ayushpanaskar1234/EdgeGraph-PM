import { useEffect, useState } from 'react'
import { changeAdminPassword } from '../../services/api'
import { applyAppearance, defaultPreferences, readPreferences, resetPreferences, savePreferences, type PersonalPreferences } from '../../services/preferences'
import type { PagePath } from './AppShell'

export interface ProfileUser { user_id?: string; full_name: string; username?: string | null; email: string; role: string; active?: boolean; last_login_at?: string | null }
export default function ProfileMenu({ user, navigate, onLogout, onSidebarChange }: { user: ProfileUser; navigate: (path: PagePath) => void; onLogout?: () => void; onSidebarChange: (value: boolean) => void }) {
  const id = user.user_id ?? 'local'
  const [preferences, setPreferences] = useState<PersonalPreferences>(() => readPreferences(id))
  const [currentPassword, setCurrentPassword] = useState(''), [newPassword, setNewPassword] = useState(''), [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState(''), [busy, setBusy] = useState(false)
  useEffect(() => { document.documentElement.dataset.userId = id; const value = readPreferences(id); setPreferences(value); applyAppearance(value.appearance); onSidebarChange(value.sidebarCollapsed)
    const media = typeof matchMedia === 'function' ? matchMedia('(prefers-color-scheme: light)') : null; const changed = () => { if (readPreferences(id).appearance === 'system') applyAppearance('system') }
    media?.addEventListener('change', changed); return () => media?.removeEventListener('change', changed)
  }, [id])
  const update = (patch: Partial<PersonalPreferences>) => { const next = { ...preferences, ...patch }; setPreferences(next); savePreferences(id, next); applyAppearance(next.appearance); if (patch.sidebarCollapsed != null) onSidebarChange(patch.sidebarCollapsed) }
  const initials = user.full_name.trim().split(/\s+/).slice(0, 2).map(part => part[0]?.toUpperCase()).join('') || '?'
  const changePassword = async (event: React.FormEvent) => { event.preventDefault(); setError('')
    if (newPassword !== confirmPassword) { setError('New passwords do not match'); return }
    setBusy(true)
    try { await changeAdminPassword(currentPassword, newPassword); setCurrentPassword(''); setNewPassword(''); setConfirmPassword(''); window.dispatchEvent(new Event('edgegraph:session-expired')) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Password change failed') }
    finally { setBusy(false) }
  }
  return <details className="shell-popover shell-profile"><summary aria-label="Profile menu"><span className="shell-avatar">{initials}</span><span className="shell-profile-name">{user.full_name}</span><span className="shell-role">{user.role}</span></summary><div className="shell-popover-content profile-content"><strong>{user.full_name}</strong><p>{user.username ? `@${user.username}` : user.email || 'Account'}</p>{user.username && user.email && <p>{user.email}</p>}<p>{user.role} access</p><p>{user.active === false ? 'Inactive' : 'Active'} · Last login {user.last_login_at ? new Date(user.last_login_at).toLocaleString() : 'Unavailable'}</p><hr />
    <label>Appearance <select aria-label="Appearance" value={preferences.appearance} onChange={event => update({ appearance: event.target.value as PersonalPreferences['appearance'] })}><option value="dark">Dark</option><option value="light">Light</option><option value="system">System</option></select></label>
    <label>Landing page <select aria-label="Preferred landing page" value={preferences.landingPage} onChange={event => update({ landingPage: event.target.value as PagePath })}>{[['/', 'Overview'], ['/monitoring', 'Live Monitoring'], ['/signal-analysis', 'Signal Analysis'], ['/diagnostics', 'AI Diagnostics'], ['/network', 'Machine Network'], ['/history', 'Alerts & History'], ['/settings', 'System Settings']].map(([path, name]) => <option key={path} value={path}>{name}</option>)}</select></label>
    <label>Default chart range <select value={preferences.chartRangeSeconds ?? ''} onChange={event => update({ chartRangeSeconds: event.target.value ? Number(event.target.value) : null })}><option value="">All retained</option><option value="10">10 s</option><option value="30">30 s</option><option value="60">60 s</option></select></label>
    <label>Graph playback speed <select value={preferences.graphPlaybackSpeed} onChange={event => update({ graphPlaybackSpeed: Number(event.target.value) })}>{[0.5, 1, 2, 5].map(speed => <option value={speed} key={speed}>{speed}x</option>)}</select></label>
    <button type="button" className="btn-secondary" onClick={() => { resetPreferences(id); setPreferences({ ...defaultPreferences }); applyAppearance('dark'); onSidebarChange(false) }}>Reset preferences</button>
    <button type="button" className="btn-secondary" onClick={() => navigate('/settings')}>Notification preferences in Settings</button>
    {user.role === 'ADMIN' && <details className="profile-password"><summary>Change password</summary><form onSubmit={event => void changePassword(event)}><label>Current password<input type="password" autoComplete="current-password" required value={currentPassword} onChange={event => setCurrentPassword(event.target.value)} /></label><label>New password<input type="password" autoComplete="new-password" minLength={15} required value={newPassword} onChange={event => setNewPassword(event.target.value)} /></label><label>Confirm new password<input type="password" autoComplete="new-password" minLength={15} required value={confirmPassword} onChange={event => setConfirmPassword(event.target.value)} /></label>{error && <p role="alert">{error}</p>}<button className="btn-primary" disabled={busy}>Change password and sign out</button></form></details>}
    {onLogout && <button type="button" className="btn-secondary" onClick={onLogout}>Sign out</button>}</div></details>
}
