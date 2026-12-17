import { useCallback, useEffect, useState } from 'react'
import { getStoredAlerts, getStoredFeatures, getStoredImpact, getStoredInferences, getStoredReadings, getStoredSession, getStoredSessions } from '../services/api'
import type { AnomalyEvent, DatabaseStatus, DataSource, SessionDetail, SessionSummary, StoredFeaturePage, StoredImpactHistory, StoredInferencePage, StoredReadingPage, TemperatureAdvisory, TemperatureRecord, VibrationRecord } from '../types/api'
import VibrationChart from './VibrationChart'
import TemperatureChart from './TemperatureChart'
import AnomalyScoreChart from './AnomalyScoreChart'
import NotificationHistory from './notifications/NotificationHistory'

const date = (value: string | null) => value ? new Date(value).toLocaleString() : '—'

export default function PersistencePanel({ database, advisory, showNotifications = true }: { database: DatabaseStatus | null; advisory?: TemperatureAdvisory | null; showNotifications?: boolean }) {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [total, setTotal] = useState(0)
  const [source, setSource] = useState<DataSource | ''>('')
  const [status, setStatus] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<SessionDetail | null>(null)
  const [vibration, setVibration] = useState<StoredReadingPage<VibrationRecord> | null>(null)
  const [temperature, setTemperature] = useState<StoredReadingPage<TemperatureRecord> | null>(null)
  const [features, setFeatures] = useState<StoredFeaturePage | null>(null)
  const [inferences, setInferences] = useState<StoredInferencePage | null>(null)
  const [alerts, setAlerts] = useState<AnomalyEvent[]>([])
  const [alertTotal, setAlertTotal] = useState(0)
  const [selectedAlert, setSelectedAlert] = useState<string | null>(null)
  const [impact, setImpact] = useState<StoredImpactHistory | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const loadSessions = useCallback(async (offset = 0) => {
    setLoading(true); setError(null)
    try {
      const page = await getStoredSessions(offset, source, status)
      setSessions(previous => offset ? [...previous, ...page.sessions] : page.sessions)
      setTotal(page.total)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Session history unavailable') }
    finally { setLoading(false) }
  }, [source, status])
  const loadAlerts = useCallback(async (offset = 0) => {
    try {
      const page = await getStoredAlerts(offset)
      setAlerts(previous => offset ? [...previous, ...page.events] : page.events)
      setAlertTotal(page.total)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Saved alert history unavailable') }
  }, [])
  useEffect(() => { if (database?.available) { void loadSessions(); void loadAlerts() } }, [database?.available, loadSessions, loadAlerts])
  useEffect(() => {
    if (!database?.available) return
    const timer = setInterval(() => { void loadSessions(); void loadAlerts() }, 10000)
    return () => clearInterval(timer)
  }, [database?.available, loadSessions, loadAlerts])
  useEffect(() => {
    if (!selected || !database?.available) { setDetail(null); return }
    let active = true
    setDetail(null); setVibration(null); setTemperature(null); setFeatures(null); setInferences(null)
    void getStoredSession(selected).then(async item => {
      const [v, t, f, i] = await Promise.all([
        getStoredReadings<VibrationRecord>(selected, 'vibration', 200, Math.max(0, item.vibration_count - 200)),
        getStoredReadings<TemperatureRecord>(selected, 'temperature', 100, Math.max(0, item.temperature_count - 100)),
        getStoredFeatures(selected, Math.max(0, item.feature_count - 100)),
        getStoredInferences(selected, Math.max(0, item.inference_count - 100)),
      ])
      if (active) { setDetail(item); setVibration(v); setTemperature(t); setFeatures(f); setInferences(i) }
    }).catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Historical session unavailable') })
    return () => { active = false }
  }, [selected, database?.available])
  useEffect(() => {
    if (!selectedAlert || !database?.available) { setImpact(null); return }
    let active = true
    setImpact(null)
    void getStoredImpact(selectedAlert).then(value => { if (active) setImpact(value) })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Stored impact unavailable') })
    return () => { active = false }
  }, [selectedAlert, database?.available])

  return <section className="space-y-5" aria-label="Persistent history">
    {showNotifications && <NotificationHistory />}
    {advisory?.source === 'LIVE_HARDWARE' && <article className="rounded-2xl border border-amber-500/40 bg-slate-800/50 p-5" aria-label="Current physical temperature advisory"><h2 className="font-semibold">Current physical temperature advisory</h2><p className="mt-1 text-sm text-amber-200">EXPERIMENTAL — UNCALIBRATED TEMPERATURE · {advisory.state}</p><p className="mt-1 text-xs text-slate-300">{advisory.reason ?? (advisory.state === 'WARNING' ? `Warning at ${advisory.latest_temperature_c?.toFixed(2)} °C` : 'No current thermal warning')}. This is a current rule-based advisory, separate from saved anomaly events.</p></article>}
    <article className="rounded-2xl border border-slate-700 bg-slate-800/50 p-6"><h2 className="text-lg font-semibold">SQLite persistence</h2><p className={`mt-2 font-semibold ${database?.state === 'AVAILABLE' ? 'text-emerald-300' : 'text-amber-300'}`}>{database?.state ?? 'UNAVAILABLE'}</p><p className="mt-2 text-sm text-slate-300">Writer: {database?.writer_running ? 'RUNNING' : 'STOPPED'} · Saved sensor records this run: {database?.persisted_sensor_records ?? '—'} · Pending: {database?.pending_operations ?? '—'} · Failed operations: {database?.failed_operations ?? '—'} · Dropped: {database?.dropped_records ?? '—'}</p><p className="mt-1 text-xs text-slate-400">Last successful write: {date(database?.last_successful_write ?? null)} · Batches: {database?.write_batches ?? '—'}</p>{database?.state !== 'AVAILABLE' && <p role="alert" className="mt-3 text-sm text-amber-200">Persistence is unavailable or degraded. Some live data may not be saved. {database?.last_error ?? ''}</p>}</article>
    <article className="rounded-2xl border border-slate-700 bg-slate-800/50 p-6"><div className="flex items-center justify-between gap-3"><h2 className="text-lg font-semibold">Saved sessions</h2><button onClick={() => void loadSessions()} disabled={!database?.available || loading} className="rounded border border-slate-600 px-3 py-1 text-sm">Refresh history</button></div><div className="mt-3 flex flex-wrap gap-3"><label className="text-sm">Source<select aria-label="History source" value={source} onChange={event => setSource(event.target.value as DataSource | '')} className="ml-2 rounded bg-slate-900 p-1"><option value="">All</option><option value="SIMULATED">SIMULATED</option><option value="LIVE_HARDWARE">LIVE_HARDWARE</option></select></label><label className="text-sm">Status<select aria-label="History status" value={status} onChange={event => setStatus(event.target.value)} className="ml-2 rounded bg-slate-900 p-1"><option value="">All</option><option value="RUNNING">RUNNING</option><option value="STOPPED">STOPPED</option><option value="INTERRUPTED">INTERRUPTED</option></select></label></div>{!sessions.length ? <p className="mt-4 text-sm text-slate-400">No saved sessions found.</p> : <ul className="mt-4 space-y-2">{sessions.map(item => <li key={item.session_id}><button onClick={() => setSelected(item.session_id)} className={`w-full rounded border p-3 text-left text-sm ${selected === item.session_id ? 'border-cyan-400' : 'border-slate-700'}`}>{item.machine_id} · {item.session_id.slice(0, 8)} · {item.source} · {item.status}<span className="block text-slate-400">{date(item.started_at)} → {date(item.ended_at)}</span></button></li>)}</ul>}{sessions.length < total && <button onClick={() => void loadSessions(sessions.length)} disabled={loading} className="mt-3 rounded border border-slate-600 px-3 py-1 text-sm">Load more sessions</button>}</article>
    {detail && <article className="space-y-4 rounded-2xl border border-amber-500/40 bg-slate-800/50 p-6" aria-label="Historical session"><div><h2 className="text-lg font-semibold">HISTORICAL DATA · {detail.source}</h2><p className="mt-1 text-sm text-slate-400">Session {detail.session_id} · {detail.status} · {date(detail.started_at)} → {date(detail.ended_at)}</p><p className="mt-1 text-xs text-slate-400">Saved: {detail.vibration_count} vibration, {detail.temperature_count} temperature, {detail.feature_count} feature windows, {detail.inference_count} inferences, {detail.event_count} events. Charts show only the most recent bounded segment.</p></div><div className="grid gap-4 lg:grid-cols-2"><div><h3>Stored vibration · last {vibration?.records.length ?? 0} of {vibration?.total ?? 0}</h3><VibrationChart records={vibration?.records ?? []} /></div><div><h3>Stored temperature · last {temperature?.records.length ?? 0} of {temperature?.total ?? 0}</h3><TemperatureChart records={temperature?.records ?? []} /></div></div><div><h3>Stored feature summary</h3>{features?.windows.length ? <p className="text-sm text-slate-300">Last window: {features.windows.at(-1)?.status} · Dynamic RMS: {features.windows.at(-1)?.combined_dynamic_rms_g?.toFixed(3) ?? 'Unavailable'} g · Temperature: {features.windows.at(-1)?.temperature_c?.toFixed(2) ?? 'Unavailable'} °C</p> : <p className="text-sm text-slate-400">No stored feature windows.</p>}<p className="text-xs text-slate-400">Historical FFT spectra were not stored; only extracted features are available.</p></div><div><h3>Stored anomaly scores · last {inferences?.results.length ?? 0} of {inferences?.total ?? 0}</h3><AnomalyScoreChart history={{ machine_id: 'M01', session_id: detail.session_id, limit: 100, results: inferences?.results ?? [] }} /></div></article>}
    <article className="rounded-2xl border border-slate-700 bg-slate-800/50 p-6"><div className="flex justify-between gap-3"><h2 className="text-lg font-semibold">Saved anomaly events</h2><button onClick={() => void loadAlerts()} disabled={!database?.available} className="rounded border border-slate-600 px-3 py-1 text-sm">Refresh alerts</button></div>{alerts.length ? <ul className="mt-3 space-y-2">{alerts.map(event => <li key={event.event_id}><button onClick={() => setSelectedAlert(event.event_id)} className="w-full rounded border border-slate-700 p-3 text-left text-sm">{event.status} · {event.machine_id} · {event.source} · session {event.session_id.slice(0, 8)}<span className="block text-slate-400">Event {event.event_id} · first {date(event.first_detected_at)} · confirmed {date(event.confirmed_at)} · resolved {date(event.resolved_at)}</span><span className="block">Score {event.latest_score.toFixed(4)} · {event.observed_issues.join(', ') || 'No listed deviations'} · {event.suggested_inspection}</span></button></li>)}</ul> : <p className="mt-3 text-sm text-slate-400">No saved anomaly events.</p>}{alerts.length < alertTotal && <button onClick={() => void loadAlerts(alerts.length)} className="mt-3 rounded border border-slate-600 px-3 py-1 text-sm">Load more alerts</button>}{selectedAlert && <div className="mt-4 border-t border-slate-700 pt-4"><h3 className="font-semibold">Historical dependency impact · {selectedAlert}</h3>{impact?.snapshots.length ? impact.snapshots.map(snapshot => <div key={snapshot.snapshot_id} className="mt-2 text-sm"><p>{snapshot.impact_state} · graph {snapshot.graph_version} · {date(snapshot.evaluated_at)}</p>{snapshot.payload.affected.length ? <ul className="mt-1 text-slate-300">{snapshot.payload.affected.filter(item => item.relationship !== 'SOURCE').map(item => <li key={item.machine_id}>{item.machine_id}: {item.dependency_impact_index.toFixed(3)} · {item.strongest_path.join(' → ')}</li>)}</ul> : <p className="text-slate-400">No active impact values in this terminal snapshot. {snapshot.payload.reason}</p>}</div>) : <p className="text-sm text-slate-400">No stored impact snapshot for this event.</p>}<p className="mt-2 text-xs text-slate-400">Historical rule-based dependency impact; not a current fault or failure probability.</p></div>}</article>
    {error && <p role="alert" className="text-rose-300">{error}</p>}
  </section>
}
