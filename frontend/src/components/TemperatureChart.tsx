import type { TemperatureRecord } from '../types/api'
import PlotlyChart, { type ChartTrace } from './PlotlyChart'

export default function TemperatureChart({ records }: { records: TemperatureRecord[] }) {
  if (records.length < 2) return <p className="text-sm text-slate-400">Waiting for temperature history.</p>
  const traces: ChartTrace[] = [{
    x: records.map(r => r.ts_ms / 1000), y: records.map(r => r.temp_c),
    name: 'Temperature', mode: 'lines', type: 'scatter', line: { color: '#fb923c', width: 2 },
  }]
  return <PlotlyChart traces={traces} xTitle="Source time (s)" yTitle="Temperature (°C)" label="Temperature history from backend" />
}
