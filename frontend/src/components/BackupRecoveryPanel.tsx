import { useEffect, useRef, useState } from 'react'
import { API_BASE_URL, csrfToken } from '../services/api'
import { useModalFocus } from './ui/useModalFocus'

type Manifest = { backup_id: string; created_at: string; backup_type: string; backup_size_bytes: number;
  application_version: string; schema_version: number; verification_status: string;
  counts: Record<string, number>; models: { file: string; model_id: string | null }[]; files: Record<string, { sha256: string; size_bytes: number }> }
type Operation = { state: string; progress_percent: number; backup_id: string | null; error: string | null }
type Statistics = { available: boolean; schema_version: number | null; database_size_bytes: number | null; wal_size_bytes: number | null;
  counts: Record<string, number> | null; oldest_recording: string | null; latest_recording: string | null;
  backup_count: number; backup_storage_bytes: number; last_successful_backup: string | null;
  available_disk_bytes: number | null; latest_integrity_check: string | null }
type Schedule = { interval: string; next_run_at: string | null; last_successful_backup: string | null; last_error: string | null }

async function request<T>(path: string, method = 'GET', body?: object): Promise<T> {
  const response = await fetch(`${API_BASE_URL}/api/backups${path}`, { method, credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken() }, body: body ? JSON.stringify(body) : undefined })
  if (response.status === 401) window.dispatchEvent(new Event('edgegraph:session-expired'))
  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try { const data = await response.json(); if (typeof data.detail === 'string') detail = data.detail } catch { /* keep HTTP status */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

const size = (bytes: number | null | undefined) => bytes == null ? 'Unavailable' : `${(bytes / 1024 / 1024).toFixed(2)} MB`
const date = (value: string | null | undefined) => value ? new Date(value).toLocaleString() : 'Unavailable'

export default function BackupRecoveryPanel() {
  const [stats, setStats] = useState<Statistics | null>(null)
  const [backups, setBackups] = useState<Manifest[]>([])
  const [operation, setOperation] = useState<Operation | null>(null)
  const [schedule, setSchedule] = useState<Schedule | null>(null)
  const [preview, setPreview] = useState<{ eligible_count: number; eligible_size_bytes: number } | null>(null)
  const [details, setDetails] = useState<Manifest | null>(null)
  const [deleteId, setDeleteId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(''), [notice, setNotice] = useState('')
  const detailsDialog = useRef<HTMLDivElement>(null), deleteDialog = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLElement | null>(null)
  useModalFocus(details !== null, detailsDialog, () => setDetails(null), trigger)
  useModalFocus(deleteId !== null, deleteDialog, () => { if (!busy) setDeleteId(null) }, trigger)

  const refresh = async () => {
    const [summary, history, progress, timing, retention] = await Promise.all([
      request<Statistics>('/statistics'), request<{ backups: Manifest[] }>(''), request<Operation>('/operation'),
      request<Schedule>('/schedule'), request<{ eligible_count: number; eligible_size_bytes: number }>('/retention-preview')])
    setStats(summary); setBackups(history.backups); setOperation(progress); setSchedule(timing); setPreview(retention)
  }
  useEffect(() => { void refresh().catch(reason => setError(reason instanceof Error ? reason.message : 'Backup data unavailable')) }, [])
  useEffect(() => {
    if (operation?.state !== 'RUNNING') return
    const timer = window.setInterval(() => {
      void request<Operation>('/operation').then(progress => {
        setOperation(progress)
        if (progress.state !== 'RUNNING') void refresh()
      }).catch(reason => setError(reason instanceof Error ? reason.message : 'Backup status unavailable'))
    }, 1200)
    return () => clearInterval(timer)
  }, [operation?.state])
  const act = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true); setError(''); setNotice('')
    try { await action(); setNotice(success); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Backup request failed') }
    finally { setBusy(false) }
  }
  const create = (backup_type: 'DATABASE' | 'PROJECT_DATA') => void act(() => request('', 'POST', { backup_type }), 'Backup started. Progress appears below.')
  const download = async (id: string) => {
    setBusy(true); setError('')
    try {
      const response = await fetch(`${API_BASE_URL}/api/backups/${id}/download`, { credentials: 'include' })
      if (!response.ok) throw new Error(`Download failed: HTTP ${response.status}`)
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a'); link.href = url; link.download = `edgegraph-${id}.zip`; link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Download failed') }
    finally { setBusy(false) }
  }
  return <section className="panel space-y-5"><h2>Backup &amp; Recovery</h2><p>Local backups contain monitoring history, accounts and security records. Keep copies on a separate drive for protection from drive failure.</p>
    {error && <p role="alert" className="state-message" data-kind="error">{error}</p>}{notice && <p role="status" className="state-message">{notice}</p>}
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[
      ['Database', size(stats?.database_size_bytes)], ['Recorded sessions', stats?.counts?.sessions?.toLocaleString() ?? 'Unavailable'],
      ['Schema', stats?.schema_version ?? 'Unavailable'], ['Available disk', size(stats?.available_disk_bytes)],
    ].map(([label, value]) => <div className="rounded-xl border border-slate-700 p-4" key={label}><p className="text-sm text-slate-400">{label}</p><strong className="text-lg">{value}</strong></div>)}</div>
    <dl className="grid grid-cols-2 gap-2 text-sm"><dt>Status</dt><dd>{stats?.available ? 'AVAILABLE' : 'UNAVAILABLE'}</dd><dt>WAL size</dt><dd>{size(stats?.wal_size_bytes)}</dd><dt>Vibration / temperature readings</dt><dd>{stats?.counts ? `${stats.counts.vibration_readings.toLocaleString()} / ${stats.counts.temperature_readings.toLocaleString()}` : 'Unavailable'}</dd><dt>Feature / inference / anomaly</dt><dd>{stats?.counts ? `${stats.counts.feature_windows} / ${stats.counts.inference_results} / ${stats.counts.anomaly_events}` : 'Unavailable'}</dd><dt>Notifications / impact snapshots</dt><dd>{stats?.counts ? `${stats.counts.notifications} / ${stats.counts.impact_snapshots}` : 'Unavailable'}</dd><dt>Oldest / latest session</dt><dd>{date(stats?.oldest_recording)} / {date(stats?.latest_recording)}</dd><dt>Backup count / storage</dt><dd>{stats ? `${stats.backup_count} / ${size(stats.backup_storage_bytes)}` : 'Unavailable'}</dd><dt>Last successful backup</dt><dd>{date(stats?.last_successful_backup)}</dd><dt>Latest integrity check</dt><dd>{stats?.latest_integrity_check ?? 'Not yet verified in this run'}</dd></dl>
    <div className="flex flex-wrap gap-2"><button type="button" className="btn-primary" disabled={busy || operation?.state === 'RUNNING'} onClick={() => create('DATABASE')}>Create Database Backup</button><button type="button" className="btn-secondary" disabled={busy || operation?.state === 'RUNNING'} onClick={() => create('PROJECT_DATA')}>Create Project Data Backup</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => void refresh()}>Refresh</button></div>
    {operation?.state === 'RUNNING' && <div role="status"><p>Backup in progress: {operation.progress_percent}%</p><progress max={100} value={operation.progress_percent} className="w-full" /></div>}
    {operation?.state === 'FAILED' && <p role="alert" className="state-message" data-kind="error">{operation.error}</p>}
    <div className="space-y-2"><h3>Automatic backups</h3><label className="block">Schedule <select value={schedule?.interval ?? 'DISABLED'} disabled={busy || !schedule} onChange={event => void act(() => request('/schedule', 'POST', { interval: event.target.value }), 'Automatic backup schedule saved.')}><option value="DISABLED">Disabled</option><option value="6_HOURS">Every 6 hours</option><option value="12_HOURS">Every 12 hours</option><option value="24_HOURS">Every 24 hours</option><option value="7_DAYS">Every 7 days</option></select></label><p className="text-sm">Next scheduled: {date(schedule?.next_run_at)}. Last error: {schedule?.last_error ?? 'None'}.</p></div>
    <div className="space-y-2"><h3>Backup history</h3><p className="text-sm">Retention preview (90 days): {preview?.eligible_count ?? 'Unavailable'} backups, {size(preview?.eligible_size_bytes)}. No automatic deletion.</p><div className="table-scroll"><table className="w-full min-w-[700px] text-left text-sm"><thead><tr>{['Backup', 'Created', 'Type', 'Size', 'Verification', 'Actions'].map(label => <th key={label} className="p-2">{label}</th>)}</tr></thead><tbody>{backups.map(item => <tr key={item.backup_id} className="border-t border-slate-700"><td className="p-2">{item.backup_id.slice(0, 8)}</td><td className="p-2">{date(item.created_at)}</td><td className="p-2">{item.backup_type}</td><td className="p-2">{size(item.backup_size_bytes)}</td><td className="p-2">{item.verification_status}</td><td className="p-2"><div className="flex flex-wrap gap-2"><button type="button" className="btn-secondary" onClick={event => { trigger.current = event.currentTarget; setDetails(item) }}>Details</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => void act(() => request(`/${item.backup_id}/verify`, 'POST'), 'Verification completed.')}>Verify</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => void download(item.backup_id)}>Download</button><button type="button" className="btn-danger" disabled={busy} onClick={event => { trigger.current = event.currentTarget; setDeleteId(item.backup_id) }}>Delete</button></div></td></tr>)}</tbody></table></div>{backups.length === 0 && <p>No completed backups yet.</p>}</div>
    <div className="space-y-2"><h3>Recovery</h3><p>Restoration is an offline administrator procedure. Stop the backend, frontend and database writer; verify the backup, create a pre-restore safety copy, then run the documented PowerShell command. A restore replaces current records and invalidates old login sessions. There is no live restore button.</p><p>Current app schema: {stats?.schema_version ?? 'Unavailable'}. Backups from a newer or unknown schema are incompatible. Serialized model files are never loaded during backup verification or database restore.</p></div>
    {details && <div className="modal-backdrop" role="presentation"><div ref={detailsDialog} tabIndex={-1} className="modal-dialog" role="dialog" aria-modal="true" aria-labelledby="backup-details-title"><h3 id="backup-details-title">Backup details</h3><p>ID: {details.backup_id}</p><p>Schema {details.schema_version} · App {details.application_version} · {details.verification_status}</p><p>{Object.keys(details.files).length} included files; {details.models.length} model metadata entries.</p><div className="max-h-56 overflow-auto text-xs">{Object.entries(details.files).map(([name, value]) => <p key={name}>{name}: SHA-256 {value.sha256}</p>)}</div><button type="button" className="btn-secondary mt-4" onClick={() => setDetails(null)}>Close</button></div></div>}
    {deleteId && <div className="modal-backdrop" role="presentation"><div ref={deleteDialog} tabIndex={-1} className="modal-dialog" role="alertdialog" aria-modal="true" aria-labelledby="backup-delete-title"><h3 id="backup-delete-title">Delete this backup?</h3><p>Backup {deleteId} will be permanently removed. Current database records will remain.</p><div className="mt-4 flex gap-2"><button type="button" className="btn-danger" disabled={busy} onClick={() => void act(async () => { await request(`/${deleteId}/delete`, 'POST', { confirm_backup_id: deleteId }); setDeleteId(null) }, 'Backup deleted.')}>Delete backup</button><button type="button" className="btn-secondary" disabled={busy} onClick={() => setDeleteId(null)}>Cancel</button></div></div></div>}
  </section>
}
