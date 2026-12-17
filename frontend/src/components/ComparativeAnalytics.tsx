import { useEffect, useMemo, useState } from 'react'
import { API_BASE_URL, comparisonPath, getHistoricalComparison, getStoredSession, getStoredSessions } from '../services/api'
import type { ComparisonSession, HistoricalComparison, OperatingStateFilter, SessionSummary } from '../types/api'
import PlotlyChart, { type ChartTrace } from './PlotlyChart'
import EmptyState from './ui/EmptyState'

const colors = ['#67dce8', '#b39bf6', '#fbbf24', '#34d399']
const states: OperatingStateFilter[] = ['ALL', 'MOTOR_OFF', 'STARTUP', 'STEADY_RUNNING', 'SHUTDOWN', 'MANUAL_TEST', 'UNKNOWN']
const features = [
  ['dynamic_rms_g', 'Dynamic RMS', 'g'], ['peak_to_peak_g', 'Peak-to-peak', 'g'],
  ['dominant_frequency_hz', 'Dominant frequency', 'Hz'],
] as const
const number = (value: number | null | undefined, digits = 3) => value == null ? 'Unavailable' : value.toFixed(digits)
const date = (value: string | null) => value ? new Date(value).toLocaleString(undefined, { timeZoneName: 'short' }) : 'Ongoing'
const label = (session: ComparisonSession) => `${session.session_id} · ${session.source}`

function bars(sessions: ComparisonSession[], axisLabels: string[], values: (session: ComparisonSession) => (number | null)[]): ChartTrace[] {
  return sessions.map((session, index) => ({ type: 'bar', x: axisLabels, y: values(session), name: label(session), marker: { color: colors[index] } }))
}

function ComparisonCharts({ result }: { result: HistoricalComparison }) {
  const sessions = result.sessions
  const temperature = sessions.flatMap((session, index): ChartTrace[] => session.temperature.series.length ? [{
    type: 'scatter', mode: 'markers', name: label(session), x: session.temperature.series.map(point => point.relative_s),
    y: session.temperature.series.map(point => point.temperature_c), marker: { color: colors[index] },
  }] : [])
  return <div className="grid gap-4 xl:grid-cols-2">
    <section className="panel"><h3>Temperature trend · session-relative time</h3><p className="panel-subtitle">Recorded points only; gaps are not filled. {sessions.some(session => session.temperature.downsampled) ? 'Some series are downsampled to at most 300 actual points.' : 'All saved points are shown.'}</p>{temperature.length ? <PlotlyChart traces={temperature} xTitle="Seconds from first session reading" yTitle="Temperature (°C)" label="Historical temperature comparison" /> : <EmptyState title="No temperature records">The selected sessions contain no measurements for this filter.</EmptyState>}</section>
    {features.map(([key, title, unit]) => <section key={key} className="panel"><h3>{title} by axis</h3><p className="panel-subtitle">Mean of valid, fully contained feature windows · {unit}</p><PlotlyChart traces={bars(sessions, ['X', 'Y', 'Z'], session => ['x', 'y', 'z'].map(axis => session.features[`${key}_${axis}`]?.mean ?? null))} xTitle="Vibration axis" yTitle={unit} label={`${title} comparison`} /></section>)}
    <section className="panel"><h3>Recorded live ML predictions</h3><p className="panel-subtitle">Offline historical assessments are excluded.</p><PlotlyChart traces={bars(sessions, ['NORMAL', 'ANOMALY'], session => session.inference.availability === 'RECORDED_LIVE' ? [session.inference.normal_count, session.inference.anomaly_count] : [null, null])} xTitle="Classification" yTitle="Recorded prediction count" label="Historical ML prediction comparison" />{result.compatibility.scores ? <p className="text-xs text-slate-300">Mean signed decision scores: {sessions.map(session => `${session.session_id.slice(0, 8)} ${number(session.inference.decision_scores?.mean, 4)}`).join(' · ')}</p> : <p className="state-message mt-2">Decision scores are not compared because model or feature contracts are incompatible or unavailable.</p>}</section>
    <section className="panel"><h3>Recorded alerts</h3><p className="panel-subtitle">Warning, anomaly, recovery and interruption are distinct event types.</p><PlotlyChart traces={bars(sessions, ['Temperature warnings', 'Anomalies', 'Measured recoveries', 'Interrupted'], session => [session.temperature.warning_count, session.alerts.confirmed_anomalies, session.alerts.measured_recoveries != null && session.temperature.recovery_count != null ? session.alerts.measured_recoveries + session.temperature.recovery_count : null, session.alerts.interrupted_anomalies != null && session.temperature.interrupted_count != null && session.alerts.sensor_disconnections != null ? session.alerts.interrupted_anomalies + session.temperature.interrupted_count + session.alerts.sensor_disconnections : null])} xTitle="Recorded event" yTitle="Count" label="Historical alert comparison" /></section>
  </div>
}

export default function ComparativeAnalytics() {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState(''), [knownId, setKnownId] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [baseline, setBaseline] = useState('')
  const [state, setState] = useState<OperatingStateFilter>('ALL')
  const [result, setResult] = useState<HistoricalComparison | null>(null)
  const [loading, setLoading] = useState(false), [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const load = async (offset = 0) => {
    setLoading(true); setError('')
    try { const page = await getStoredSessions(offset); setSessions(previous => offset ? [...previous, ...page.sessions.filter(item => !previous.some(existing => existing.session_id === item.session_id))] : page.sessions); setTotal(page.total) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Saved sessions unavailable') }
    finally { setLoading(false) }
  }
  useEffect(() => { void load() }, [])
  const filtered = useMemo(() => sessions.filter(item => `${item.session_id} ${item.source} ${item.machine_id} ${item.status}`.toLowerCase().includes(search.trim().toLowerCase())), [sessions, search])
  const toggle = (id: string) => {
    setResult(null); setError('')
    if (selected.includes(id)) {
      const remaining = selected.filter(item => item !== id)
      setSelected(remaining)
      if (baseline === id) setBaseline(remaining[0] ?? '')
    } else if (selected.length >= 4) setError('Select at most four sessions.')
    else { setSelected([...selected, id]); if (!baseline) setBaseline(id) }
  }
  const addKnown = async () => {
    const id = knownId.trim()
    if (!id) return
    setError('')
    try { const item = await getStoredSession(id); setSessions(previous => previous.some(row => row.session_id === id) ? previous : [item, ...previous]); if (!selected.includes(id)) toggle(id); setKnownId('') }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Unknown session ID') }
  }
  const compare = async () => {
    if (selected.length < 2 || !baseline) { setError('Select 2 to 4 sessions and a baseline.'); return }
    setBusy(true); setError(''); setResult(null)
    try { setResult(await getHistoricalComparison(selected, baseline, state)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Comparison unavailable') }
    finally { setBusy(false) }
  }
  const exportCsv = async () => {
    if (!result) return
    setBusy(true); setError('')
    try {
      const response = await fetch(`${API_BASE_URL}${comparisonPath(result.sessions.map(item => item.session_id), result.baseline_id, result.operating_state, true)}`, { credentials: 'include', cache: 'no-store' })
      if (response.status === 401) window.dispatchEvent(new Event('edgegraph:session-expired'))
      if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(typeof body?.detail === 'string' ? body.detail : `CSV export failed (HTTP ${response.status})`) }
      const url = URL.createObjectURL(await response.blob())
      const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'edgegraph-session-comparison.csv'; anchor.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'CSV export failed') }
    finally { setBusy(false) }
  }
  return <section className="space-y-5" aria-label="Comparative analytics">
    <div><h2 className="text-lg font-semibold">Compare saved sessions</h2><p className="panel-subtitle">Read-only historical statistics. Select 2–4 saved sessions; different sources remain separate series.</p></div>
    <div className="panel space-y-4"><div className="flex flex-wrap items-end gap-3"><label className="text-sm">Search loaded sessions<input type="search" className="mt-1 block w-full" value={search} onChange={event => setSearch(event.target.value)} placeholder="ID, source, machine or status" /></label><label className="text-sm">Add known session ID<input className="mt-1 block w-full" value={knownId} onChange={event => setKnownId(event.target.value)} placeholder="Full saved session ID" /></label><button type="button" className="btn-secondary" onClick={() => void addKnown()}>Add session</button></div>
      <p className="text-xs text-slate-400">Showing {sessions.length} of {total} recent sessions. Search covers loaded sessions; use a full ID for older records.</p>
      <div className="comparison-session-list" role="group" aria-label="Select 2 to 4 sessions">{filtered.map(item => <label key={item.session_id} className="comparison-session"><input type="checkbox" checked={selected.includes(item.session_id)} onChange={() => toggle(item.session_id)} /><span><strong>{item.machine_id} · {item.session_id.slice(0, 12)}</strong><small>{item.source} · {item.status} · {date(item.started_at)}</small></span></label>)}{!filtered.length && <p className="state-message">No loaded sessions match this search.</p>}</div>
      {sessions.length < total && <button type="button" className="btn-secondary" disabled={loading} onClick={() => void load(sessions.length)}>{loading ? 'Loading…' : 'Load more sessions'}</button>}
      <div className="flex flex-wrap items-end gap-3"><label className="text-sm">Baseline session<select aria-label="Baseline session" className="mt-1 block w-full" value={baseline} onChange={event => { setBaseline(event.target.value); setResult(null) }}><option value="">Select baseline</option>{selected.map(id => <option key={id} value={id}>{id.slice(0, 12)}</option>)}</select></label><label className="text-sm">Operating state<select aria-label="Operating state filter" className="mt-1 block w-full" value={state} onChange={event => { setState(event.target.value as OperatingStateFilter); setResult(null) }}>{states.map(item => <option key={item} value={item}>{item.replaceAll('_', ' ')}</option>)}</select></label><button type="button" className="btn-primary" disabled={busy || selected.length < 2 || !baseline} onClick={() => void compare()}>{busy ? 'Working…' : 'Compare sessions'}</button><button type="button" className="btn-secondary" onClick={() => { setSelected([]); setBaseline(''); setState('ALL'); setResult(null); setError('') }}>Reset comparison</button>{result && <button type="button" className="btn-secondary" disabled={busy} onClick={() => void exportCsv()}>Export comparison CSV</button>}</div>
      {selected.length < 2 && <p className="text-xs text-slate-400">Select at least two sessions to compare.</p>}{error && <p role="alert" className="state-message" data-kind="error">{error}</p>}
    </div>
    {result && <><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{result.sessions.map(session => <article key={session.session_id} className="metric-card"><strong>{session.session_id.slice(0, 8)} {session.session_id === result.baseline_id ? '· baseline' : ''}</strong><p className="mt-2 text-sm">{session.source} · {session.machine_id}</p><p className="mt-1 text-xs text-slate-300">Duration {session.duration_s == null ? 'Unavailable' : number(session.duration_s, 1) + ' s'} · {session.vibration_count} vibration · {session.temperature_count} temperature · {session.valid_windows} valid windows · {session.invalid_windows} invalid</p><p className="mt-1 text-xs text-slate-400">{number(session.effective_sampling_hz, 1)} Hz · {session.calibration_status ?? 'Calibration not recorded'}</p></article>)}</div>
      {result.warnings.length > 0 && <div className="state-message" data-kind="warning"><strong>Comparison limits</strong><ul className="mt-1 list-disc pl-5">{result.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul></div>}
      <div className="panel"><h3>Data availability and provenance</h3><div className="table-scroll mt-3"><table className="w-full min-w-[700px] text-left text-xs"><thead><tr><th>Session</th><th>Annotations</th><th>Inference</th><th>Model</th><th>Impacts</th></tr></thead><tbody>{result.sessions.map(session => <tr key={session.session_id}><td>{session.session_id.slice(0, 12)}</td><td>{session.source !== 'LIVE_HARDWARE' ? 'Not applicable' : session.annotations_missing ? 'Missing' : `${session.annotations.length} saved; ${session.transition_crossing_windows} crossing windows`}</td><td>{session.inference.availability} · {session.inference.offline_count} offline</td><td>{session.inference.models.map(model => `${model.model_id} ${model.model_version} · schema ${model.feature_contract} · ${model.provenance}`).join('; ') || 'No recorded live model'}</td><td>{session.alerts.impact_snapshot_count ?? 'Unavailable'} snapshots · {session.alerts.affected.map(item => `${item.machine_id} ${item.max_impact_index.toFixed(3)}`).join(', ') || 'none recorded'}</td></tr>)}</tbody></table></div></div>
      <div className="panel"><h3>Recorded alert lifecycle</h3><div className="table-scroll mt-3"><table className="w-full min-w-[680px] text-left text-xs"><thead><tr>{['Session', 'Temperature warnings', 'Measured temperature recoveries', 'Interrupted warnings', 'Warning duration', 'Confirmed anomalies', 'Measured anomaly recoveries', 'Interrupted anomalies', 'Sensor disconnections'].map(title => <th key={title}>{title}</th>)}</tr></thead><tbody>{result.sessions.map(session => <tr key={session.session_id}><td>{session.session_id.slice(0, 12)}</td><td>{session.temperature.warning_count ?? 'Unavailable'}</td><td>{session.temperature.recovery_count ?? 'Unavailable'}</td><td>{session.temperature.interrupted_count ?? 'Unavailable'}</td><td>{session.temperature.measured_warning_duration_s == null ? 'Unavailable' : `${number(session.temperature.measured_warning_duration_s, 1)} s`}</td><td>{session.alerts.confirmed_anomalies ?? 'Unavailable'}</td><td>{session.alerts.measured_recoveries ?? 'Unavailable'}</td><td>{session.alerts.interrupted_anomalies ?? 'Unavailable'}</td><td>{session.alerts.sensor_disconnections ?? 'Unavailable'}</td></tr>)}</tbody></table></div></div>
      <ComparisonCharts result={result} />
      <div className="panel"><h3>Descriptive statistics and baseline changes</h3><p className="panel-subtitle">Absolute = session mean − baseline mean; percentage is omitted for zero baselines, signed ML scores and incompatible values.</p><div className="table-scroll max-h-[560px] overflow-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead><tr>{['Session', 'Metric', 'Count', 'Min', 'Max', 'Mean', 'Median', 'Std dev', 'Δ mean', 'Δ %'].map(text => <th key={text}>{text}</th>)}</tr></thead><tbody>{result.sessions.flatMap(session => {
        const metrics = [['temperature_c', { ...session.temperature.statistics, unit: '°C' }], ...Object.entries(session.features), ...(session.inference.decision_scores ? [['decision_score', { ...session.inference.decision_scores, unit: 'signed score' }]] : [])] as [string, { count: number; min: number | null; max: number | null; mean: number | null; median: number | null; std_dev: number | null; unit?: string }][]
        return metrics.map(([name, metric]) => { const delta = result.deltas[session.session_id][name === 'temperature_c' ? 'mean_c' : name === 'decision_score' ? 'mean_score' : name]; return <tr key={`${session.session_id}-${name}`}><td>{session.session_id.slice(0, 8)}</td><td>{name.replaceAll('_', ' ')} ({metric.unit ?? '—'})</td><td>{metric.count}</td><td>{number(metric.min)}</td><td>{number(metric.max)}</td><td>{number(metric.mean)}</td><td>{number(metric.median)}</td><td>{number(metric.std_dev)}</td><td>{number(delta?.absolute)}</td><td>{delta?.percent == null ? 'Unavailable' : `${delta.percent.toFixed(1)}%`}</td></tr> })
      })}</tbody></table></div></div>
      <p className="text-xs text-slate-400">{result.limitations.join(' · ')}. Physical temperature is EXPERIMENTAL — UNCALIBRATED when calibration is unverified.</p>
    </>}
  </section>
}
