import { useState } from 'react'
import type { AlertsResponse, AnomalyLatest, DatabaseStatus, FFTLatest, FeatureLatest, GraphSnapshot, HardwareStatus, HealthResponse, LatestResponse, ModelStatus, ModelSelection, ProcessingStatus, SensorHistory, SimulationStatus, SystemStatus, TemperatureAdvisory, TemperatureRecord, VibrationRecord } from '../types/api'
import type { PagePath } from '../components/layout/AppShell'
import MetricCard from '../components/ui/MetricCard'
import NetworkPreview from '../components/NetworkPreview'
import StatusBadge from '../components/ui/StatusBadge'
import VibrationChart from '../components/VibrationChart'
import TemperatureChart from '../components/TemperatureChart'
import FFTChart from '../components/FFTChart'
import SignalProcessingPanel from '../components/SignalProcessingPanel'
import { API_BASE_URL } from '../services/api'
import HardwareConnectionPanel from '../components/HardwareConnectionPanel'
import PhysicalDatasetPanel from '../components/PhysicalDatasetPanel'
import PhysicalLiveControls from '../components/PhysicalLiveControls'
import PhysicalTemperatureConfig from '../components/PhysicalTemperatureConfig'
import UserManagement from '../components/UserManagement'
import BackupRecoveryPanel from '../components/BackupRecoveryPanel'
import { NotificationSettings } from '../components/notifications/NotificationUi'
import { useNotificationEvents } from '../components/notifications/NotificationProvider'

export interface WorkspaceData {
  health: HealthResponse | null
  system: SystemStatus | null
  latest: LatestResponse | null
  processing: ProcessingStatus | null
  features: FeatureLatest | null
  fft: FFTLatest | null
  vibrationHistory: SensorHistory<VibrationRecord> | null
  temperatureHistory: SensorHistory<TemperatureRecord> | null
  model: ModelStatus | null
  modelSelection: ModelSelection | null
  anomaly: AnomalyLatest | null
  alerts: AlertsResponse | null
  graph: GraphSnapshot | null
  database: DatabaseStatus | null
  simulation: SimulationStatus | null
  hardware: HardwareStatus | null
}

const value = (n: number | null | undefined, digits = 3) => n == null ? null : n.toFixed(digits)
const date = (s: string | null | undefined) => s ? new Date(s).toLocaleString() : 'Unavailable'
const empty = (message: string) => <p className="text-sm text-slate-400">{message}</p>
const head = (title: string, subtitle: string) => <div className="page-intro"><h2>{title}</h2><p>{subtitle}</p></div>

function TemperatureGauge({ reading, advisory }: { reading: number | null; advisory: TemperatureAdvisory | null | undefined }) {
  const warn = advisory?.warning_threshold_c, clear = advisory?.clear_threshold_c
  if (reading == null || warn == null || clear == null || warn <= clear) return <p className="state-message">Temperature gauge unavailable until a fresh reading and configured thresholds are present.</p>
  const span = Math.max(2, warn - clear)
  const low = clear - span, high = warn + span
  const percent = Math.max(0, Math.min(100, (reading - low) / (high - low) * 100))
  return <div className="temperature-gauge" role="img" aria-label={`Current temperature ${reading.toFixed(2)} degrees Celsius, clearance ${clear} degrees, warning ${warn} degrees`}><div className="temperature-gauge-track"><span className="temperature-gauge-clear" /><span className="temperature-gauge-warn" /><span className="temperature-gauge-needle" style={{ left: `${percent}%` }} /></div><div className="temperature-gauge-labels"><span>Clearance {clear} °C</span><strong>{reading.toFixed(2)} °C</strong><span>Warning {warn} °C</span></div><p>{advisory?.source === 'LIVE_HARDWARE' ? 'EXPERIMENTAL — UNCALIBRATED TEMPERATURE. These thresholds are advisory only.' : 'Configured advisory thresholds for this source.'}</p></div>
}

export function TemperatureAdvisoryPanel({ advisory, compact = false }: { advisory: TemperatureAdvisory | null | undefined; compact?: boolean }) {
  const threshold = advisory?.warning_threshold_c
  const label = advisory?.state?.replaceAll('_', ' ') ?? 'Unavailable'
  return <section className="panel" aria-label="Temperature advisory"><h2>Temperature advisory · rule based</h2>
    <p className={`mt-2 text-sm ${advisory?.state === 'WARNING' ? 'text-amber-200' : 'text-slate-300'}`}>{label}</p>
    {advisory?.source === 'LIVE_HARDWARE' && <p className="mt-1 text-xs font-bold text-amber-200">EXPERIMENTAL — UNCALIBRATED TEMPERATURE</p>}
    <p className="mt-2 text-xs text-slate-400">{advisory?.reason ?? (threshold == null ? 'No compatible threshold configured.' : `${advisory?.source === 'LIVE_HARDWARE' ? 'Experimental demonstration' : 'Synthetic demonstration'} warning at ${threshold} °C; clears below ${advisory?.clear_threshold_c} °C.`)}</p>
    {!compact && <p className="mt-2 text-xs text-slate-400">{advisory?.configuration_provenance ?? 'Configuration unavailable'} · Current reading {advisory?.state === 'STALE' ? 'stale' : advisory?.latest_temperature_c == null ? 'unavailable' : `${advisory.latest_temperature_c.toFixed(2)} °C`} · Independent of Isolation Forest and graph impact.</p>}
    {advisory?.suggested_inspection && <p className="mt-2 text-xs text-amber-200">{advisory.suggested_inspection}</p>}
  </section>
}

export function OverviewPage({ data, navigate, role = 'ADMIN' }: { data: WorkspaceData; navigate: (path: PagePath) => void; role?: string }) {
  const { system, latest, features, anomaly, alerts, graph, database, processing } = data
  const notifications = useNotificationEvents()
  const running = system?.acquisition_status === 'RUNNING'
  const result = anomaly?.state === 'READY' && !anomaly.historical ? anomaly.result : null
  const window = features?.state === 'READY' && !features.historical ? features.window : null
  const impacted = graph?.impact.availability === 'ACTIVE' ? graph.impact.affected.filter(item => item.relationship !== 'SOURCE').length : null
  const recentNotifications = notifications.filter(event => event.session_id === system?.session_id || event.event_type.startsWith('SENSOR_')).slice(-3).reverse()
  return <div className="space-y-5">
    {head('M01 · DC Motor', system?.active_data_source === 'LIVE_HARDWARE' ? 'USB serial source · physical calibration pending' : 'Physical test-machine representation · synthetic demonstration')}
    <div className="overview-hero"><div><span className="data-badge">{system?.active_data_source ?? 'NO ACTIVE SOURCE'}</span><h3>{system?.machine_condition?.replaceAll('_', ' ') ?? 'Not evaluated'}</h3><p>{running ? `Session ${system?.session_id?.slice(0, 8) ?? 'unknown'} · ${latest?.vibration_freshness ?? 'unavailable'} vibration · ${latest?.temperature_freshness ?? 'unavailable'} temperature` : role === 'ADMIN' ? 'Monitoring is paused. Start a simulation or connect hardware from System Settings to collect measurements.' : 'Monitoring is paused. Waiting for an administrator to start acquisition.'}</p></div><div className="overview-actions"><button className="btn-primary" onClick={() => navigate('/monitoring')}>Open live monitoring</button><button className="btn-secondary" onClick={() => navigate('/diagnostics')}>Inspect model</button>{!running && role === 'ADMIN' && <button className="btn-secondary" onClick={() => navigate('/settings')}>Configure acquisition</button>}</div></div>
    <details className="panel"><summary className="cursor-pointer font-semibold">Model applicability and source details</summary><p className="mt-2 text-sm text-slate-300">Active source: {data.modelSelection?.source ?? 'none'} · Applicable model: {data.modelSelection?.active_model?.model_id ?? 'none'} · Current inference: {data.modelSelection?.current_inference_eligible ? 'eligible' : 'unavailable'}</p><p className="mt-1 text-xs text-amber-200">{data.modelSelection?.reason ?? 'Model status unavailable'}</p><p className="mt-1 text-xs text-slate-400">Experimental physical model: {data.modelSelection?.experimental_physical_model.state ?? 'unavailable'} · 9 vibration features · live mode {data.modelSelection?.experimental_physical_model.live_inference_enabled ? 'enabled' : 'disabled'} · hardware checks {data.modelSelection?.experimental_physical_model.hardware_verification_status ?? 'unverified'}</p></details>
    <div className="flex flex-wrap items-center gap-2 text-xs"><span className="data-badge">{system?.active_data_source ?? 'NO ACTIVE SOURCE'}</span><span className="status-pill">Acquisition {system?.acquisition_status ?? 'UNAVAILABLE'}</span><span className="status-pill">Session {system?.session_id?.slice(0, 8) ?? 'none'}</span></div>
    <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="Current machine metrics">
      <MetricCard label="Temperature" value={running && latest?.temperature_freshness === 'FRESH' ? value(latest.temperature?.temp_c, 2) : null} unit="°C" tone={system?.temperature_advisory?.state === 'WARNING' ? 'warn' : latest?.temperature_freshness === 'FRESH' ? 'default' : 'warn'} pulse={system?.temperature_advisory?.state === 'WARNING'} note={system?.temperature_advisory?.state === 'WARNING' ? `Above warning by ${value((system.temperature_advisory.latest_temperature_c ?? 0) - (system.temperature_advisory.warning_threshold_c ?? 0), 2)} °C` : system?.temperature_advisory?.reason ?? (latest?.temperature_freshness ?? 'No data')} sparkline={data.temperatureHistory?.records.map(item => item.temp_c)} />
      <button type="button" className="metric-link" onClick={() => navigate('/signal-analysis')}><MetricCard label="Dynamic vibration RMS" value={running ? value(window?.combined_dynamic_rms_g) : null} unit="g" note="Mean removed, three axes" /></button>
      <button type="button" className="metric-link" onClick={() => navigate('/signal-analysis')}><MetricCard label="Dominant X frequency" value={running ? value(window?.x?.dominant_frequency_hz, 2) : null} unit="Hz" note="From current feature window" /></button>
      <button type="button" className="metric-link" onClick={() => navigate('/diagnostics')}><MetricCard label="Isolation Forest score" value={result ? value(result.decision_function_score, 4) : null} note="Signed; not a failure probability" tone={result?.classification === 'ANOMALY' ? 'bad' : 'default'} /></button>
      <MetricCard label="Active confirmed events" value={alerts ? alerts.events.filter(event => event.status === 'ACTIVE' && event.session_id === system?.session_id).length : null} note="Current session" />
      <button type="button" className="metric-link" onClick={() => navigate('/network')}><MetricCard label="Potentially affected" value={impacted} note="Virtual downstream machines" tone={impacted ? 'warn' : 'default'} /></button>
      <MetricCard label="Sensor freshness" value={running ? `${latest?.vibration_freshness ?? 'Unavailable'} / ${latest?.temperature_freshness ?? 'Unavailable'}` : null} tone={running && latest?.vibration_freshness === 'FRESH' && latest?.temperature_freshness === 'FRESH' ? 'good' : 'neutral'} note="Vibration / temperature, tracked separately" />
      <MetricCard label="Observed sampling" value={running ? value(processing?.quality?.effective_rate_hz, 1) : null} unit="Hz" note="Current vibration feature window" />
    </section>
    <TemperatureAdvisoryPanel advisory={system?.temperature_advisory} compact />
    <div className="grid gap-4 xl:grid-cols-2"><section className="panel"><h2>Recent vibration</h2><p className="panel-subtitle">{running ? `Current ${system?.active_data_source ?? 'unknown'} session` : 'No live acquisition'}</p><VibrationChart records={data.vibrationHistory?.records ?? []} /></section><section className="panel"><h2>Temperature trend</h2><p className="panel-subtitle">Independent sensor stream</p><TemperatureChart records={data.temperatureHistory?.records ?? []} advisory={system?.temperature_advisory} live /></section></div>
    <div className="grid gap-4 xl:grid-cols-3"><section className="panel"><div className="flex justify-between gap-2"><h2>Dependency network</h2><button onClick={() => navigate('/network')} className="text-sm text-sky-300 underline">Explore</button></div><NetworkPreview graph={graph} /></section><section className="panel"><h2>Module status</h2><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>Acquisition</dt><dd>{system?.acquisition_status ?? 'Unavailable'}</dd><dt>Signal processing</dt><dd>{processing?.state ?? 'Unavailable'}</dd><dt>AI inference</dt><dd>{anomaly?.state ?? 'Unavailable'}</dd><dt>Dependency impact</dt><dd>{graph?.impact.availability ?? 'Unavailable'}</dd><dt>SQLite persistence</dt><dd>{database?.state ?? 'Unavailable'}</dd><dt>USB serial</dt><dd>{system?.hardware_status ?? 'Unavailable'}</dd></dl></section><section className="panel"><div className="flex items-center justify-between gap-3"><h2>Recent alerts</h2><button onClick={() => navigate('/history')} className="text-sm text-sky-300 underline">Open history</button></div>{recentNotifications.length ? <ul className="mt-4 space-y-2 text-sm">{recentNotifications.map(event => <li key={event.event_id} className="border-b border-slate-700 pb-2"><div className="flex flex-wrap items-center gap-2"><StatusBadge status={event.status} /><strong>{event.event_type.replaceAll('_', ' ')}</strong></div><small className="block text-slate-400">{date(event.occurred_at)} · {event.source ?? 'unknown source'}</small></li>)}</ul> : alerts?.events.length ? <ul className="mt-4 space-y-2 text-sm">{alerts.events.slice(-3).reverse().map(event => <li key={event.event_id} className="border-b border-slate-700 pb-2"><StatusBadge status={event.status} /> · {event.machine_id} · {event.source}<small className="block text-slate-400">{date(event.confirmed_at)}</small></li>)}</ul> : empty('No recent alerts for this session.')}</section></div>
  </div>
}

export function LiveMonitoringPage({ data }: { data: WorkspaceData }) {
  const { system, latest, processing } = data
  const notifications = useNotificationEvents()
  const warningStarted = [...notifications].reverse().find(event => event.session_id === system?.session_id && event.event_type === 'TEMPERATURE_WARNING')
  const warningSeconds = system?.temperature_advisory?.state === 'WARNING' && warningStarted ? Math.max(0, Math.floor((Date.now() - Date.parse(warningStarted.occurred_at)) / 1000)) : null
  const running = system?.acquisition_status === 'RUNNING'
  const vibration = running && latest?.vibration_freshness === 'FRESH' ? latest.vibration : null
  const temperature = running && latest?.temperature_freshness === 'FRESH' ? latest.temperature : null
  return <div className="space-y-5">{head('Latest M01 readings', 'Independent vibration and temperature streams from the selected source')}
    <TemperatureAdvisoryPanel advisory={system?.temperature_advisory} />
    {warningSeconds != null && <p className="text-sm text-amber-200">Temperature warning active for {warningSeconds} seconds.</p>}
    <div className="flex flex-wrap items-center gap-2 text-xs"><span className="data-badge">{latest?.source ?? 'NO ACTIVE SOURCE'}</span><span>{!system ? 'Backend unavailable; readings are not live.' : running ? 'Live acquisition' : latest?.vibration || latest?.temperature ? 'Historical; acquisition stopped' : 'No retained readings'}</span><span>Session {system?.session_id ?? 'none'}</span></div>
    <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="Latest sensor readings"><MetricCard label="X-axis acceleration" value={value(vibration?.ax_g)} unit="g" sparkline={data.vibrationHistory?.records.map(item => item.ax_g)} /><MetricCard label="Y-axis acceleration" value={value(vibration?.ay_g)} unit="g" sparkline={data.vibrationHistory?.records.map(item => item.ay_g)} /><MetricCard label="Z-axis acceleration" value={value(vibration?.az_g)} unit="g" sparkline={data.vibrationHistory?.records.map(item => item.az_g)} /><MetricCard label="Temperature" value={value(temperature?.temp_c, 2)} unit="°C" tone={system?.temperature_advisory?.state === 'WARNING' ? 'warn' : temperature ? 'default' : 'warn'} pulse={system?.temperature_advisory?.state === 'WARNING'} note={system?.temperature_advisory?.state === 'WARNING' ? `Above warning by ${value((system.temperature_advisory.latest_temperature_c ?? 0) - (system.temperature_advisory.warning_threshold_c ?? 0), 2)} °C` : system?.temperature_advisory?.reason ?? (latest?.source === 'LIVE_HARDWARE' ? 'Uncalibrated physical temperature' : undefined)} sparkline={data.temperatureHistory?.records.map(item => item.temp_c)} /></section>
    <section className="grid gap-3 sm:grid-cols-2" aria-label="Current model alert status"><MetricCard label="Vibration anomaly" value={data.anomaly?.state === 'READY' && !data.anomaly.historical ? data.anomaly.result?.classification ?? 'Unavailable' : null} tone={data.anomaly?.state === 'READY' && data.anomaly.result?.classification === 'ANOMALY' ? 'bad' : data.anomaly?.state === 'READY' ? 'default' : 'neutral'} pulse={data.anomaly?.state === 'READY' && data.anomaly.result?.event_status === 'CONFIRMED'} note={data.anomaly?.state === 'READY' && data.anomaly.result ? `${data.anomaly.result.model_id} · score ${data.anomaly.result.decision_function_score.toFixed(4)} · ${data.anomaly.result.event_status}` : data.anomaly?.reason ?? 'No current eligible inference'} /><MetricCard label="Thermal advisory" value={system?.temperature_advisory?.state ?? null} tone={system?.temperature_advisory?.state === 'WARNING' ? 'warn' : system?.temperature_advisory?.state === 'BELOW_THRESHOLD' ? 'good' : 'neutral'} note={system?.temperature_advisory?.reason ?? 'Independent rule-based temperature state'} /></section>
    <TemperatureGauge reading={temperature?.temp_c ?? null} advisory={system?.temperature_advisory} />
    <section className="panel"><h2>Acquisition details</h2><dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-4"><div><dt className="text-slate-400">Vibration freshness</dt><dd>{latest?.vibration_freshness ?? 'Unavailable'}</dd></div><div><dt className="text-slate-400">Temperature freshness</dt><dd>{latest?.temperature_freshness ?? 'Unavailable'}</dd></div><div><dt className="text-slate-400">Accepted / rejected</dt><dd>{system ? `${system.accepted_count} / ${system.rejected_count}` : 'Unavailable'}</dd></div><div><dt className="text-slate-400">Target / observed vibration</dt><dd>{processing?.quality ? `${processing.quality.target_rate_hz.toFixed(1)} / ${value(processing.quality.effective_rate_hz, 1) ?? 'Unavailable'} Hz` : 'Unavailable'}</dd></div><div><dt className="text-slate-400">Last sensor receipt</dt><dd>{date([latest?.vibration?.host_received_at, latest?.temperature?.host_received_at].filter((v): v is string => !!v).sort().at(-1))}</dd></div><div><dt className="text-slate-400">Acquisition state</dt><dd>{system?.acquisition_status ?? 'Unavailable'}</dd></div></dl></section>
    <div className="grid gap-4 xl:grid-cols-2"><section className={`panel ${data.anomaly?.state === 'READY' && data.anomaly.result?.event_status === 'CONFIRMED' ? 'border-rose-500/70' : ''}`}><h2>Vibration · X / Y / Z</h2><p className="panel-subtitle">Blue / green / violet · source time in seconds</p><VibrationChart records={data.vibrationHistory?.records ?? []} /></section><section className={`panel ${system?.temperature_advisory?.state === 'WARNING' ? 'border-amber-500/70' : ''}`}><h2>Temperature history</h2><p className="panel-subtitle">Orange · independent source time in seconds{data.temperatureHistory?.source === 'LIVE_HARDWARE' ? ` · ${data.hardware?.temperature_sensor_type ?? 'physical sensor'} · uncalibrated` : ''}</p><TemperatureChart records={data.temperatureHistory?.records ?? []} advisory={system?.temperature_advisory} live /></section></div>
  </div>
}

export function SignalAnalysisPage({ data }: { data: WorkspaceData }) { return <div className="space-y-5">{head('Signal analysis', 'Backend-computed spectrum, features and sampling quality')}
  <section className="panel"><h2>Time-domain vibration</h2><p className="panel-subtitle">Retained source-time samples for the current session</p><VibrationChart records={data.vibrationHistory?.records ?? []} /></section>
  <section className="panel"><h2>FFT spectrum</h2><p className="panel-subtitle">Frequency (Hz) · amplitude (g) · source {data.fft?.spectrum?.source ?? 'unavailable'}</p>{data.fft ? <FFTChart result={data.fft} /> : empty('FFT unavailable while the backend is disconnected.')}{data.fft?.spectrum && <p className="mt-2 text-xs text-slate-400">Resolution {value(data.fft.spectrum.frequency_resolution_hz, 2)} Hz · Nyquist {value(data.fft.spectrum.nyquist_hz, 2)} Hz</p>}</section>
  {data.processing && data.features ? <SignalProcessingPanel processing={data.processing} features={data.features} /> : <section className="panel"><h2>Signal processing</h2>{empty('Processing status unavailable.')}</section>}
  </div> }

export function SettingsPage({ data, connection, retry, onChanged, role = 'ADMIN' }: { data: WorkspaceData; connection: string; retry: () => void; onChanged: () => Promise<void>; role?: string }) {
  const { system, health, model, database, simulation } = data
  const [category, setCategory] = useState('general')
  const categories = [['general', 'General'], ['acquisition', 'Acquisition'], ['hardware', 'Hardware connection'], ['dataset', 'Physical dataset collection'], ['inference', 'Experimental physical inference'], ['temperature', 'Temperature advisory'], ['notifications', 'Notification preferences'], ['users', 'User management'], ['audit', 'Security'], ['backup', 'Backup & Recovery'], ['system', 'System information']] as const
  return <div className="space-y-5">{head('System settings', 'Choose an area to inspect or configure')}
    <div className="settings-workspace"><nav className="settings-navigation" aria-label="Settings categories">{categories.filter(([key]) => role === 'ADMIN' || !['acquisition', 'hardware', 'dataset', 'inference', 'users', 'audit', 'backup'].includes(key)).map(([key, label]) => <button type="button" key={key} aria-current={category === key ? 'page' : undefined} onClick={() => setCategory(key)}>{label}</button>)}</nav><div className="settings-content">
    <div hidden={category !== 'system'} className="grid gap-4 xl:grid-cols-2"><section className="panel"><div className="flex justify-between gap-3"><h2>Connection</h2><button onClick={retry} className="text-sm text-sky-300 underline">Retry connection</button></div><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>API status</dt><dd>{connection}</dd><dt>Backend address</dt><dd className="break-all">{API_BASE_URL}</dd><dt>API version</dt><dd>{health?.version ?? 'Unavailable'}</dd></dl></section>
    <section className="panel"><h2>Data sources</h2><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>SIMULATED</dt><dd>Implemented</dd><dt>REPLAYED</dt><dd>Not implemented</dd><dt>LIVE_HARDWARE</dt><dd>NTC serial ingestion verified; temperature calibration pending</dd></dl><p className="mt-3 text-xs text-slate-400">Only one acquisition source can run at a time.</p></section>
    <section className="panel"><h2>Simulation configuration</h2><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>Scenario</dt><dd>{system?.scenario ?? 'Unavailable'}</dd><dt>Vibration target</dt><dd>{simulation ? `${simulation.vibration_target_hz} Hz` : 'Unavailable'}</dd><dt>Temperature target</dt><dd>{simulation ? `${simulation.temperature_target_hz} Hz` : 'Unavailable'}</dd><dt>Acquisition</dt><dd>{system?.acquisition_status ?? 'Unavailable'}</dd><dt>Session ID</dt><dd className="break-all">{system?.session_id ?? 'None'}</dd></dl></section>
    <section className="panel"><h2>Model</h2><p className="mt-2 text-xs font-bold text-amber-300">SYNTHETIC DEMONSTRATION MODEL</p><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>Readiness</dt><dd>{model?.state ?? 'Unavailable'}</dd><dt>Version</dt><dd>{model?.model_version ?? 'Unavailable'}</dd><dt>Provenance</dt><dd>{model?.training_provenance ?? 'Unavailable'}</dd><dt>Supported source</dt><dd>{model?.applicability ?? 'Unavailable'}</dd></dl></section>
    <section className="panel"><h2>SQLite persistence</h2><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>Availability</dt><dd>{database?.state ?? 'Unavailable'}</dd><dt>Schema</dt><dd>{database?.schema_version ?? 'Unavailable'}</dd><dt>Writer</dt><dd>{database?.writer_running ? 'RUNNING' : 'STOPPED'}</dd><dt>Pending</dt><dd>{database?.pending_operations ?? 'Unavailable'}</dd><dt>Saved operations</dt><dd>{database?.persisted_operations ?? 'Unavailable'}</dd><dt>Failed / dropped</dt><dd>{database ? `${database.failed_operations} / ${database.dropped_records}` : 'Unavailable'}</dd><dt>Last write</dt><dd>{date(database?.last_successful_write)}</dd></dl>{database?.last_error && <p role="alert" className="mt-3 text-amber-200">{database.last_error}</p>}</section>
    <section className="panel"><h2>Physical integration</h2><p className="mt-3 text-sm text-amber-200">{system?.hardware_status ?? 'Unavailable'}</p><p className="mt-2 text-sm text-slate-400">Detected temperature sensor: {data.hardware?.temperature_sensor_type ?? 'unidentified'}. Physical temperature calibration is pending.</p></section></div>
    <div hidden={category !== 'acquisition'} className="panel"><h2>Acquisition</h2><p className="mt-2 text-sm text-slate-300">Start and stop controls are available in the workspace control bar. Only one source may run at a time.</p><dl className="mt-4 grid grid-cols-2 gap-3 text-sm"><dt>Current source</dt><dd>{system?.active_data_source ?? 'None'}</dd><dt>Status</dt><dd>{system?.acquisition_status ?? 'Unavailable'}</dd><dt>Scenario</dt><dd>{system?.scenario ?? 'Unavailable'}</dd><dt>Session</dt><dd className="break-all">{system?.session_id ?? 'None'}</dd></dl></div>
    {role === 'ADMIN' && <div hidden={category !== 'hardware'}><HardwareConnectionPanel hardware={data.hardware} online={connection === 'connected'} simulationRunning={system?.simulation_status === 'RUNNING'} onChanged={onChanged} /></div>}
    {role === 'ADMIN' && <div hidden={category !== 'dataset'}><PhysicalDatasetPanel sessionId={data.hardware?.session_id ?? null} connected={connection === 'connected'} visible={category === 'dataset'} /></div>}
    {role === 'ADMIN' && <div hidden={category !== 'inference'} className="panel"><h2>Experimental physical inference</h2><PhysicalLiveControls selection={data.modelSelection} hardware={data.hardware} onChanged={onChanged} /></div>}
    <div hidden={category !== 'temperature'} className="grid gap-4 xl:grid-cols-2">{role === 'ADMIN' && <PhysicalTemperatureConfig onChanged={onChanged} />}<TemperatureAdvisoryPanel advisory={system?.temperature_advisory} /></div>
    <div hidden={category !== 'notifications'}><NotificationSettings /></div>
    {role === 'ADMIN' && <div hidden={category !== 'users' && category !== 'audit'}><UserManagement mode={category === 'audit' ? 'audit' : 'users'} /></div>}
    {role === 'ADMIN' && category === 'backup' && <BackupRecoveryPanel />}
    <section hidden={category !== 'general'} className="panel"><h2>About EdgeGraph-PM</h2><p className="mt-2 text-sm text-slate-300">A local academic prototype combining sensor-based condition monitoring, signal processing, Isolation Forest anomaly assessment and directed dependency impact analysis.</p>{role === 'VIEWER' && <p className="mt-2 text-sm text-slate-400">Viewer access is read-only. Operational controls require an authorized administrator.</p>}</section>
    </div></div>
  </div>
}
