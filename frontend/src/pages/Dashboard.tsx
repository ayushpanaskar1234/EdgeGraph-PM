import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { API_BASE_URL, changeScenario, getAlerts, getAnomalyHistory, getDatabaseStatus, getGraph, getHardwareStatus, getHealth, getLatest, getLatestAnomaly, getLatestFFT, getLatestFeatures, getModelMetadata, getModelStatus, getProcessingStatus, getSimulationStatus, getSystemStatus, getTemperatureHistory, getVibrationHistory, startSimulation, stopSimulation } from '../services/api'
import type { AnomalyHistory, ModelMetadataResponse, Scenario, SimulationStatus } from '../types/api'
import AppShell, { pageForPath, type PagePath } from '../components/layout/AppShell'
import { LiveMonitoringPage, OverviewPage, SettingsPage, SignalAnalysisPage, TemperatureAdvisoryPanel, type WorkspaceData } from './WorkspacePages'

const AIMonitoringPanel = lazy(() => import('../components/AIMonitoringPanel'))
const MachineGraphPanel = lazy(() => import('../components/MachineGraphPanel'))
const PersistencePanel = lazy(() => import('../components/PersistencePanel'))

type Connection = 'checking' | 'connected' | 'disconnected'
type Snapshot = WorkspaceData & { metadata: ModelMetadataResponse | null; anomalyHistory: AnomalyHistory | null }
const blank = (): Snapshot => ({ health: null, system: null, latest: null, processing: null, features: null, fft: null, vibrationHistory: null, temperatureHistory: null, model: null, metadata: null, anomaly: null, anomalyHistory: null, alerts: null, graph: null, database: null, simulation: null, hardware: null })
const scenarios: { value: Scenario; label: string }[] = [
  { value: 'NORMAL', label: 'Normal' },
  { value: 'ABNORMAL_VIBRATION', label: 'Abnormal Vibration' },
  { value: 'ELEVATED_TEMPERATURE', label: 'Elevated Temperature' },
]

export default function Dashboard() {
  const [page, setPage] = useState<PagePath>(() => pageForPath(window.location.pathname))
  const [connection, setConnection] = useState<Connection>('checking')
  const [data, setData] = useState<Snapshot>(blank)
  const [scenarioChoice, setScenarioChoice] = useState<Scenario>('NORMAL')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const active = useRef(false)
  const polling = useRef<number | null>(null)
  const pendingRef = useRef(false)
  const revision = useRef(0)

  const navigate = useCallback((path: PagePath) => {
    if (window.location.pathname !== path) window.history.pushState(null, '', path)
    revision.current += 1
    setPage(path)
  }, [])
  useEffect(() => {
    const onPop = () => { revision.current += 1; setPage(pageForPath(window.location.pathname)) }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const refresh = useCallback(async () => {
    const requestRevision = revision.current
    if (polling.current === requestRevision) return
    polling.current = requestRevision
    try {
      const [health, system, latest, processing, features, model, anomaly, database] = await Promise.all([
        getHealth(), getSystemStatus(), getLatest(), getProcessingStatus(), getLatestFeatures(),
        getModelStatus(), getLatestAnomaly(), getDatabaseStatus().catch(() => null),
      ])
      const sameSession = latest.session_id === system.session_id
      const scopedLatest = sameSession ? latest : null
      const scopedFeatures = features.window && features.window.session_id !== system.session_id ? null : features
      const scopedAnomaly = anomaly.result && anomaly.result.session_id !== system.session_id ? null : anomaly
      const extra: Partial<Snapshot> = {}
      if (page === '/' || page === '/monitoring') {
        const [vibrationHistory, temperatureHistory] = await Promise.all([getVibrationHistory(), getTemperatureHistory()])
        extra.vibrationHistory = vibrationHistory.session_id === system.session_id ? vibrationHistory : null
        extra.temperatureHistory = temperatureHistory.session_id === system.session_id ? temperatureHistory : null
      }
      if (page === '/signal-analysis') extra.fft = await getLatestFFT()
      if (page === '/diagnostics') {
        const [metadata, anomalyHistory, alerts] = await Promise.all([getModelMetadata(), getAnomalyHistory(), getAlerts()])
        extra.metadata = metadata
        extra.anomalyHistory = anomalyHistory.session_id === system.session_id ? anomalyHistory : null
        extra.alerts = alerts
      }
      if (page === '/' || page === '/network') extra.graph = await getGraph()
      if (page === '/') extra.alerts = await getAlerts()
      if (page === '/settings') {
        const [simulation, hardware] = await Promise.all([getSimulationStatus(), getHardwareStatus()])
        extra.simulation = simulation
        extra.hardware = hardware
      }
      if (!active.current || requestRevision !== revision.current) return
      setData(previous => ({ ...(previous.system?.session_id === system.session_id ? previous : blank()), health, system,
        latest: scopedLatest, processing, features: scopedFeatures, model, anomaly: scopedAnomaly, database, ...extra }))
      setConnection('connected')
      setError(null)
      if (!pendingRef.current) setScenarioChoice(system.scenario)
    } catch (reason) {
      if (active.current && requestRevision === revision.current) {
        setConnection('disconnected')
        setData(blank())
        setError(reason instanceof Error ? reason.message : 'Unable to reach the backend.')
      }
    } finally { if (polling.current === requestRevision) polling.current = null }
  }, [page])

  useEffect(() => {
    active.current = true
    let alive = true
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => { await refresh(); if (alive) timer = setTimeout(() => { void poll() }, 1000) }
    void poll()
    return () => { alive = false; active.current = false; revision.current += 1; clearTimeout(timer) }
  }, [refresh])

  const act = async (operation: () => Promise<SimulationStatus>) => {
    if (pendingRef.current || connection !== 'connected') return
    pendingRef.current = true
    setPending(true)
    setError(null)
    try {
      const confirmed = await operation()
      setScenarioChoice(confirmed.scenario)
      revision.current += 1
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Simulation operation failed.')
      await refresh()
    } finally { pendingRef.current = false; setPending(false) }
  }

  const online = connection === 'connected'
  const view = online ? data : blank()
  const running = view.system?.acquisition_status === 'RUNNING'
  const simulationRunning = view.system?.simulation_status === 'RUNNING'
  const hardwareRunning = view.system?.active_data_source === 'LIVE_HARDWARE'
  const controls = <section className="control-bar" aria-label="Simulation controls"><span className="control-label">SIMULATION CONTROLS</span>
    <label className="text-xs text-slate-300">Scenario <select aria-label="Scenario" value={scenarioChoice} disabled={!online || pending || hardwareRunning} onChange={event => void act(() => changeScenario(event.target.value as Scenario))}>{scenarios.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
    <button disabled={!online || pending || running} onClick={() => void act(() => startSimulation(scenarioChoice))} className="bg-sky-400 text-slate-950">Start Simulation</button>
    <button disabled={!online || pending || !simulationRunning} onClick={() => void act(stopSimulation)} className="border border-slate-500 text-slate-100">Stop Simulation</button>
    <span className="control-meta">{view.system?.active_data_source ?? 'NO ACTIVE SOURCE'} · {running ? 'RUNNING' : online ? 'STOPPED' : 'UNAVAILABLE'} · Session {view.system?.session_id?.slice(0, 8) ?? 'none'} · Accepted {view.system?.accepted_count ?? '—'} · Rejected {view.system?.rejected_count ?? '—'}</span>
  </section>

  let content
  if (page === '/') content = <OverviewPage data={view} navigate={navigate} />
  else if (page === '/monitoring') content = <LiveMonitoringPage data={view} />
  else if (page === '/signal-analysis') content = <SignalAnalysisPage data={view} />
  else if (page === '/diagnostics') content = view.model && view.metadata && view.anomaly && view.anomalyHistory && view.alerts
    ? <div className="space-y-5">{hardwareRunning && <section className="panel" role="status"><h2>Physical model not calibrated</h2><p className="mt-2 text-sm text-amber-200">The available Isolation Forest is trained on synthetic data only. Physical readings may be plotted and processed, but they cannot produce a current model classification or dependency impact.</p></section>}<TemperatureAdvisoryPanel advisory={view.system?.temperature_advisory} /><AIMonitoringPanel model={view.model} metadata={view.metadata} anomaly={view.anomaly} history={view.anomalyHistory} alerts={view.alerts} /></div>
    : <section className="panel"><h2>AI diagnostics</h2><p className="mt-3 text-sm text-slate-400">{online ? 'Loading model assessment…' : 'Model assessment unavailable while the API is disconnected.'}</p></section>
  else if (page === '/network') content = view.graph ? <MachineGraphPanel graph={view.graph} /> : <section className="panel"><h2>Machine Dependency Network</h2><p className="mt-3 text-sm text-slate-400">{online ? 'Loading graph…' : 'Graph unavailable while the API is disconnected.'}</p></section>
  else if (page === '/history') content = online ? <PersistencePanel database={view.database} /> : <section className="panel"><h2>SQLite persistence and history</h2><p className="mt-3 text-sm text-slate-400">History unavailable while the API is disconnected.</p></section>
  else content = <SettingsPage data={view} connection={connection} retry={() => void refresh()} onChanged={refresh} />

  return <AppShell page={page} navigate={navigate} connection={connection} system={view.system} model={view.model} database={view.database} version={view.health?.version ?? null} controls={controls}>
    {error && <p role="alert" className="mb-5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">{error} {connection === 'disconnected' && <>Check the backend at {API_BASE_URL}, then retry from System Settings.</>}</p>}
    <Suspense fallback={<section className="panel"><h2>Loading workspace</h2><p className="mt-2 text-sm text-slate-400">Preparing this view…</p></section>}>{content}</Suspense>
  </AppShell>
}
