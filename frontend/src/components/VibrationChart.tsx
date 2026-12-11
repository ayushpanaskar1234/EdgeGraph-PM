import type { VibrationRecord } from '../types/api'
import PlotlyChart, { type ChartTrace } from './PlotlyChart'

export default function VibrationChart({ records }: { records: VibrationRecord[] }) {
  if (records.length < 2) return <p className="text-sm text-slate-400">Waiting for vibration history.</p>
  const x = records.map(record => record.ts_ms / 1000)
  const traces: ChartTrace[] = [
    { x, y: records.map(r => r.ax_g), name: 'X', mode: 'lines', type: 'scatter', line: { color: '#38bdf8' } },
    { x, y: records.map(r => r.ay_g), name: 'Y', mode: 'lines', type: 'scatter', line: { color: '#4ade80' } },
    { x, y: records.map(r => r.az_g), name: 'Z', mode: 'lines', type: 'scatter', line: { color: '#a78bfa' } },
  ]
  return <PlotlyChart traces={traces} xTitle="Source time (s)" yTitle="Acceleration (g)" label="Vibration X Y Z history from backend" />
}
