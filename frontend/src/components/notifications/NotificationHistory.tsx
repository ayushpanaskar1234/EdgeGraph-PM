import { useEffect, useRef, useState } from 'react'
import { getNotificationHistory } from '../../services/api'
import type { LiveNotification } from '../../types/api'
import { useOptionalNotifications } from './NotificationProvider'
import StatusBadge from '../ui/StatusBadge'
import { useModalFocus } from '../ui/useModalFocus'

export default function NotificationHistory() {
  const [events, setEvents] = useState<LiveNotification[]>([])
  const [type, setType] = useState('')
  const [severity, setSeverity] = useState('')
  const [source, setSource] = useState('')
  const [status, setStatus] = useState('')
  const [search, setSearch] = useState('')
  const [session, setSession] = useState('')
  const [selected, setSelected] = useState<LiveNotification | null>(null)
  const detailDialog = useRef<HTMLDivElement>(null)
  const [error, setError] = useState<string | null>(null)
  const notifications = useOptionalNotifications()
  useModalFocus(selected !== null, detailDialog, () => setSelected(null))
  const visible = events.filter(event => (!session || event.session_id === session) && `${event.event_type} ${event.message} ${event.machine_id} ${event.source ?? ''} ${event.session_id ?? ''}`.toLowerCase().includes(search.trim().toLowerCase()))
  const sessions = [...new Set(events.map(event => event.session_id).filter((id): id is string => !!id))]
  useEffect(() => {
    let active = true
    const query = new URLSearchParams({ limit: '100' })
    if (type) query.set('category', type)
    if (severity) query.set('severity', severity)
    if (source) query.set('source', source)
    if (status) query.set('status', status)
    void getNotificationHistory(query).then(value => { if (active) { setEvents(value.events); setError(null) } })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Notification history unavailable') })
    return () => { active = false }
  }, [type, severity, source, status])
  return <section className="panel" aria-label="Notification history"><h2>Notification history</h2><p className="mt-1 text-xs text-slate-400">Saved transition events; historical entries do not trigger new pop-ups or sounds.</p>
    <div className="mt-3 flex flex-wrap items-end gap-2 text-sm"><label>Type <select value={type} onChange={event => setType(event.target.value)}><option value="">All</option>{['TEMPERATURE', 'VIBRATION', 'SENSOR', 'GRAPH'].map(item => <option key={item}>{item}</option>)}</select></label><label>Severity <select value={severity} onChange={event => setSeverity(event.target.value)}><option value="">All</option>{['INFO', 'WARNING', 'CRITICAL', 'RECOVERY'].map(item => <option key={item}>{item}</option>)}</select></label><label>Source <select value={source} onChange={event => setSource(event.target.value)}><option value="">All</option><option>SIMULATED</option><option>LIVE_HARDWARE</option></select></label><label>State <select value={status} onChange={event => setStatus(event.target.value)}><option value="">All</option><option>ACTIVE</option><option>RESOLVED</option><option>INTERRUPTED</option></select></label><label>Loaded session <select value={session} onChange={event => setSession(event.target.value)}><option value="">All loaded</option>{sessions.map(id => <option key={id} value={id}>{id.slice(0, 12)}</option>)}</select></label><label>Search loaded events <input type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Type, source, session or message" /></label></div>
    {error && <p role="alert" className="mt-2 text-amber-200">{error}</p>}
    <div className="table-scroll mt-3 max-h-96 overflow-y-auto"><table className="w-full min-w-[720px] text-left text-xs"><thead><tr><th className="p-2">Time / source</th><th className="p-2">Event</th><th className="p-2">Severity / status</th><th className="p-2">Details</th><th className="p-2">Display actions</th></tr></thead><tbody>{visible.map(event => <tr key={event.event_id} className="border-t border-slate-700"><td className="p-2 align-top">{new Date(event.occurred_at).toLocaleString()}<span className="block text-slate-400">{event.source ?? 'unknown'} · {event.machine_id}</span></td><td className="p-2 align-top font-semibold">{event.event_type.replaceAll('_', ' ')}</td><td className="p-2 align-top"><StatusBadge status={event.severity} /><div className="mt-1"><StatusBadge status={event.status} /></div></td><td className="p-2 align-top">{event.message}<span className="block text-slate-400">{event.provenance ?? 'No calibration provenance'} {event.threshold_c != null ? `· threshold ${event.threshold_c} °C` : ''} {typeof event.measured_values.duration_seconds === 'number' ? `· duration ${event.measured_values.duration_seconds.toFixed(1)} s` : ''}</span></td><td className="p-2 align-top"><button type="button" onClick={() => setSelected(event)} className="mr-2 text-sky-300">Inspect</button><button type="button" onClick={() => notifications?.markRead(event.event_id)} className="mr-2 text-sky-300">{notifications?.isRead(event.event_id) ? 'Read' : 'Mark read'}</button><button type="button" onClick={() => notifications?.acknowledge(event.event_id)} className="text-sky-300">Acknowledge</button></td></tr>)}</tbody></table></div>{visible.length === 0 && <p className="state-message mt-3">No saved notification events match these filters.</p>}{selected && <div className="modal-backdrop event-drawer-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setSelected(null) }}><div ref={detailDialog} tabIndex={-1} className="modal-dialog event-detail-drawer" role="dialog" aria-modal="true" aria-labelledby="event-detail-title"><div className="flex justify-between gap-2"><h3 id="event-detail-title">{selected.event_type.replaceAll('_', ' ')}</h3><button type="button" className="btn-secondary" onClick={() => setSelected(null)}>Close</button></div><p className="mt-3 text-sm">{selected.message}</p><dl className="mt-4 grid grid-cols-2 gap-3 text-xs"><dt>Occurred</dt><dd>{new Date(selected.occurred_at).toLocaleString(undefined, { timeZoneName: 'short' })}</dd><dt>Severity</dt><dd>{selected.severity}</dd><dt>Status</dt><dd>{selected.status}</dd><dt>Source</dt><dd>{selected.source ?? 'Unknown'}</dd><dt>Session</dt><dd className="break-all">{selected.session_id ?? 'None'}</dd><dt>Machine</dt><dd>{selected.machine_id}</dd><dt>Provenance</dt><dd>{selected.provenance ?? 'Unavailable'}</dd></dl><p className="mt-4 text-xs text-slate-400">Acknowledging a notice only changes its display state; it does not resolve the underlying warning.</p></div></div>}
  </section>
}
