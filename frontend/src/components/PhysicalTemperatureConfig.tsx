import { useEffect, useState } from 'react'
import { getPhysicalTemperatureConfig, setPhysicalTemperatureConfig } from '../services/api'

export default function PhysicalTemperatureConfig({ onChanged }: { onChanged: () => Promise<void> }) {
  const [warning, setWarning] = useState('')
  const [clearance, setClearance] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  useEffect(() => { void getPhysicalTemperatureConfig().then(value => {
    setWarning(value.warning_threshold_c?.toString() ?? '')
    setClearance(value.clear_threshold_c?.toString() ?? '')
    setEnabled(value.enabled)
  }).catch(error => setMessage(error instanceof Error ? error.message : 'Configuration unavailable')) }, [])
  const save = async () => {
    const high = Number(warning), low = Number(clearance)
    if (!warning || !clearance || !Number.isFinite(high) || !Number.isFinite(low) || low >= high) {
      setMessage('Enter both temperatures; clearance must be lower than warning.')
      return
    }
    try { const result = await setPhysicalTemperatureConfig(high, low, enabled); setMessage(result.enabled ? 'Experimental advisory enabled for this session.' : 'Experimental advisory disabled.'); await onChanged() }
    catch (error) { setMessage(error instanceof Error ? error.message : 'Configuration failed') }
  }
  const input = 'rounded border border-slate-500 bg-slate-900 px-2 py-1 text-slate-100 focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400'
  return <section className="panel" aria-label="Physical temperature configuration"><h2>Experimental physical temperature advisory</h2>
    <p className="mt-1 text-xs text-amber-200">EXPERIMENTAL — UNCALIBRATED TEMPERATURE. Values such as 32 °C warning and 30 °C clearance are demonstration settings, not verified motor overheating limits.</p>
    <div className="mt-3 grid gap-2 text-sm sm:grid-cols-2"><label className="grid gap-1">Warning temperature (°C)<input type="number" step="any" value={warning} onChange={event => setWarning(event.target.value)} className={input} /></label>
      <label className="grid gap-1">Warning clearance temperature (°C)<input type="number" step="any" value={clearance} onChange={event => setClearance(event.target.value)} className={input} /></label></div>
    <label className="mt-3 flex gap-2 text-sm"><input type="checkbox" checked={enabled} onChange={event => setEnabled(event.target.checked)} />Enable experimental thermal advisory for the active physical session</label>
    <button type="button" onClick={() => void save()} className="mt-3 rounded border border-slate-500 px-3 py-1 text-sm">Save thermal settings</button>
    {message && <p role="alert" className="mt-2 text-sm text-amber-200">{message}</p>}
  </section>
}
