import { useCallback, useEffect, useRef, useState } from 'react'
import { API_BASE_URL, changeScenario, getHealth, getLatest, getLatestFFT, getLatestFeatures, getProcessingStatus, getSystemStatus, getTemperatureHistory, getVibrationHistory, startSimulation, stopSimulation } from '../services/api'
import type { FFTLatest, FeatureLatest, HealthResponse, LatestResponse, ProcessingStatus, Scenario, SensorHistory, SimulationStatus, SystemStatus, TemperatureRecord, VibrationRecord } from '../types/api'
import VibrationChart from '../components/VibrationChart'
import TemperatureChart from '../components/TemperatureChart'
import FFTChart from '../components/FFTChart'
import SignalProcessingPanel from '../components/SignalProcessingPanel'

type Snapshot = { health: HealthResponse; system: SystemStatus; latest: LatestResponse; processing: ProcessingStatus; features: FeatureLatest; fft: FFTLatest; vibrationHistory: SensorHistory<VibrationRecord>; temperatureHistory: SensorHistory<TemperatureRecord> }
type Connection = 'checking' | 'connected' | 'disconnected'

const scenarios: { value: Scenario; label: string }[] = [
  { value: 'NORMAL', label: 'Normal' },
  { value: 'ABNORMAL_VIBRATION', label: 'Abnormal Vibration' },
  { value: 'ELEVATED_TEMPERATURE', label: 'Elevated Temperature' },
]

const futureModules = ['AI anomaly detection', 'Graph analysis', 'Historical database']

function reading(value: number | undefined): string {
  return value === undefined ? '—' : value.toFixed(3)
}

function timeLabel(value: string | null): string {
  return value ? new Date(value).toLocaleString() : 'No updates yet'
}

export default function Dashboard() {
  const [connection, setConnection] = useState<Connection>('checking')
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [scenarioChoice, setScenarioChoice] = useState<Scenario>('NORMAL')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const active = useRef(false)
  const polling = useRef(false)
  const pendingRef = useRef(false)

  const refresh = useCallback(async () => {
    if (polling.current) return
    polling.current = true
    try {
      const health = await getHealth()
      const system = await getSystemStatus()
      const latest = await getLatest()
      const [processing, features, fft, vibrationHistory, temperatureHistory] = await Promise.all([
        getProcessingStatus(), getLatestFeatures(), getLatestFFT(), getVibrationHistory(), getTemperatureHistory(),
      ])
      if (active.current) {
        setSnapshot({ health, system, latest, processing, features, fft, vibrationHistory, temperatureHistory })
        setConnection('connected')
        setError(null)
        if (!pendingRef.current) setScenarioChoice(system.scenario)
      }
    } catch (reason) {
      if (active.current) {
        setConnection('disconnected')
        setError(reason instanceof Error ? reason.message : 'Unable to reach the backend.')
      }
    } finally {
      polling.current = false
    }
  }, [])

  useEffect(() => {
    active.current = true
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      await refresh()
      if (active.current) timer = setTimeout(() => { void poll() }, 1000)
    }
    void poll()
    return () => { active.current = false; clearTimeout(timer) }
  }, [refresh])

  const act = async (operation: () => Promise<SimulationStatus>) => {
    if (pending || connection !== 'connected') return
    pendingRef.current = true
    setPending(true)
    setError(null)
    try {
      const confirmed = await operation()
      setScenarioChoice(confirmed.scenario)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Operation failed.')
      await refresh()
    } finally {
      pendingRef.current = false
      setPending(false)
    }
  }

  const online = connection === 'connected'
  const system = online ? snapshot?.system : null
  const latest = online ? snapshot?.latest : null
  const running = system?.acquisition_status === 'RUNNING'
  const vibration = latest?.vibration
  const temperature = latest?.temperature
  const hasSimulatedReadings = latest?.source === 'SIMULATED' && (vibration || temperature)
  const processing = online ? snapshot?.processing : null
  const features = online ? snapshot?.features : null
  const fft = online ? snapshot?.fft : null
  const vibrationHistory = online ? snapshot?.vibrationHistory.records ?? [] : []
  const temperatureHistory = online ? snapshot?.temperatureHistory.records ?? [] : []
  const lastUpdated = [vibration?.host_received_at, temperature?.host_received_at].filter((value): value is string => Boolean(value)).sort().at(-1) ?? null
  const statusLabel = connection === 'checking' ? 'Checking connection' : online ? 'Connected' : 'Disconnected'

  return (
    <div className="min-h-screen bg-[#0b1220] text-slate-100">
      <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-12">
        <header className="flex flex-col justify-between gap-6 border-b border-slate-700/70 pb-8 sm:flex-row sm:items-end">
          <div><p className="mb-2 text-xs font-semibold uppercase tracking-[0.24em] text-cyan-400">Local monitoring prototype</p><h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">EdgeGraph-PM</h1><p className="mt-2 text-slate-400">Machine Condition Monitoring</p></div>
          <div className="flex items-center gap-3 rounded-xl border border-slate-700 bg-slate-800/60 px-4 py-3" role="status" aria-live="polite"><span className={`h-2.5 w-2.5 rounded-full ${online ? 'bg-emerald-400' : connection === 'checking' ? 'animate-pulse bg-amber-400' : 'bg-rose-400'}`} /><span className="text-sm font-medium">{statusLabel}</span></div>
        </header>

        <main className="mt-9 space-y-8">
          <section className="grid gap-5 md:grid-cols-[1.4fr_1fr]">
            <div className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-6">
              <div className="flex flex-wrap items-start justify-between gap-4"><div><h2 className="text-lg font-semibold">System information</h2><p className="mt-1 text-sm text-slate-400">API availability is separate from sensor acquisition.</p></div><button onClick={() => void refresh()} className="rounded-lg border border-cyan-500/60 px-4 py-2 text-sm font-medium text-cyan-200 hover:bg-cyan-500/10">Retry connection</button></div>
              <dl className="mt-7 grid gap-5 sm:grid-cols-2"><div><dt className="text-xs uppercase tracking-wider text-slate-500">Backend availability</dt><dd className="mt-2 font-medium">{statusLabel}</dd></div><div><dt className="text-xs uppercase tracking-wider text-slate-500">API version</dt><dd className="mt-2 font-medium">{online ? snapshot?.health.version : 'Unavailable'}</dd></div><div><dt className="text-xs uppercase tracking-wider text-slate-500">Machine condition</dt><dd className="mt-2 font-medium">Not evaluated</dd></div><div><dt className="text-xs uppercase tracking-wider text-slate-500">Hardware integration</dt><dd className="mt-2 font-medium">Not implemented</dd></div></dl>
              {error && <p role="alert" className="mt-6 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-200">{error} {connection === 'disconnected' && <>Check the backend at {API_BASE_URL}, then retry.</>}</p>}
            </div>
            <div className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-6"><h2 className="text-lg font-semibold">Current data source</h2><p className="mt-5 text-xl font-medium text-slate-300">{system?.active_data_source ?? 'No active data source'}</p><p className="mt-2 text-sm text-slate-400">Selected: {system?.selected_source ?? 'None'} · Acquisition: {system?.acquisition_status ?? 'Unavailable'}</p><p className="mt-3 text-sm text-slate-400">Session: {system?.session_id ? system.session_id.slice(0, 8) : 'None'}</p><p className="mt-2 text-sm text-slate-400">Vibration: {system?.vibration_freshness ?? 'NO_DATA'} · Temperature: {system?.temperature_freshness ?? 'NO_DATA'}</p></div>
          </section>

          <section className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-6" aria-labelledby="simulation-heading"><div className="flex flex-wrap items-start justify-between gap-4"><div><h2 id="simulation-heading" className="text-lg font-semibold">Simulation controls</h2><p className="mt-1 text-sm text-slate-400">Synthetic demonstration data for M01; no physical motor connection.</p></div><p className={`rounded-full px-3 py-1 text-xs font-semibold ${running ? 'bg-emerald-500/15 text-emerald-300' : 'bg-slate-700 text-slate-300'}`}>Simulation {online ? running ? 'running' : 'stopped' : 'unavailable'}</p></div><div className="mt-6 flex flex-wrap items-end gap-3"><label className="text-sm text-slate-300">Scenario<select aria-label="Scenario" value={scenarioChoice} disabled={!online || pending} onChange={(event) => void act(() => changeScenario(event.target.value as Scenario))} className="mt-2 block rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-slate-100">{scenarios.map((scenario) => <option key={scenario.value} value={scenario.value}>{scenario.label}</option>)}</select></label><button disabled={!online || pending || running} onClick={() => void act(() => startSimulation(scenarioChoice))} className="rounded-lg bg-cyan-500 px-4 py-2 font-medium text-slate-950 disabled:cursor-not-allowed disabled:opacity-40">Start Simulation</button><button disabled={!online || pending || !running} onClick={() => void act(stopSimulation)} className="rounded-lg border border-slate-500 px-4 py-2 font-medium disabled:cursor-not-allowed disabled:opacity-40">Stop Simulation</button></div><p className="mt-4 text-sm text-slate-400">Selected scenario: {system?.scenario ?? 'Unavailable'} · Accepted: {system?.accepted_count ?? '—'} · Rejected: {system?.rejected_count ?? '—'}</p></section>

          <section aria-labelledby="readings-heading"><div className="mb-4 flex flex-wrap items-center gap-3"><h2 id="readings-heading" className="text-lg font-semibold">Latest M01 readings</h2>{hasSimulatedReadings && <span className="rounded-md bg-amber-400/15 px-2 py-1 text-xs font-bold tracking-wider text-amber-300">SIMULATED DATA</span>}{hasSimulatedReadings && !running && <span className="text-sm text-amber-200">Historical; acquisition stopped</span>}</div><p className="mb-4 text-sm text-slate-400">{connection === 'checking' ? 'Loading readings…' : !online ? 'Backend unavailable; readings are not live.' : !hasSimulatedReadings ? 'No sensor readings yet. Start simulation to generate synthetic data.' : `Latest update: ${timeLabel(lastUpdated)}`}</p><div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{([['X-axis acceleration', reading(vibration?.ax_g), 'g'], ['Y-axis acceleration', reading(vibration?.ay_g), 'g'], ['Z-axis acceleration', reading(vibration?.az_g), 'g'], ['Temperature', reading(temperature?.temp_c), '°C']] as const).map(([label, value, unit]) => <div key={label} className="rounded-xl border border-slate-700/70 bg-slate-800/40 p-5"><h3 className="text-sm text-slate-400">{label}</h3><p className="mt-3 text-2xl font-semibold tabular-nums">{value} <span className="text-sm font-normal text-slate-400">{unit}</span></p></div>)}</div></section>

          <section aria-labelledby="charts-heading"><div className="mb-4 flex flex-wrap items-center gap-3"><h2 id="charts-heading" className="text-lg font-semibold">Signal charts</h2>{(vibrationHistory.length > 0 || temperatureHistory.length > 0 || fft?.spectrum) && <span className="rounded-md bg-amber-400/15 px-2 py-1 text-xs font-bold tracking-wider text-amber-300">SIMULATED DATA</span>}{!running && online && (vibrationHistory.length > 0 || fft?.spectrum) && <span className="text-sm text-amber-200">Historical; acquisition stopped</span>}</div><div className="grid gap-5 lg:grid-cols-2"><div className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-5"><h3 className="mb-4 font-medium">Live vibration</h3>{online ? <VibrationChart records={vibrationHistory} /> : <p className="text-sm text-slate-400">Unavailable while backend is disconnected.</p>}</div><div className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-5"><h3 className="mb-4 font-medium">Temperature trend</h3>{online ? <TemperatureChart records={temperatureHistory} /> : <p className="text-sm text-slate-400">Unavailable while backend is disconnected.</p>}</div><div className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-5 lg:col-span-2"><h3 className="mb-4 font-medium">FFT spectrum</h3>{online && fft ? <FFTChart result={fft} /> : <p className="text-sm text-slate-400">{connection === 'checking' ? 'Loading processing state…' : 'Unavailable while backend is disconnected.'}</p>}</div></div></section>

          {processing && features ? <SignalProcessingPanel processing={processing} features={features} /> : <section className="rounded-2xl border border-slate-700/70 bg-slate-800/50 p-6"><h2 className="text-lg font-semibold">Signal processing</h2><p className="mt-2 text-sm text-slate-400">{connection === 'checking' ? 'Loading processing state…' : 'Unavailable while backend is disconnected.'}</p></section>}

          <section><h2 className="mb-4 text-lg font-semibold">Module status</h2><div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"><article className="rounded-xl border border-slate-700/70 bg-slate-800/40 p-5"><h3 className="font-medium">Signal processing</h3><p className="mt-5 text-xs font-semibold uppercase tracking-wider text-cyan-300">Implemented · {processing?.state ?? 'Unavailable'}</p></article>{futureModules.map((name) => <article key={name} className="rounded-xl border border-slate-700/70 bg-slate-800/40 p-5"><h3 className="font-medium">{name}</h3><p className="mt-5 text-xs font-semibold uppercase tracking-wider text-amber-300">Not implemented</p></article>)}</div></section>
        </main>
        <footer className="mt-10 border-t border-slate-700/70 pt-5 text-xs text-slate-500">Academic prototype · Simulation scenarios are not machine-health classifications.</footer>
      </div>
    </div>
  )
}
