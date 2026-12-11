import type { AnomalyHistory } from '../types/api'
import PlotlyChart, { type ChartTrace } from './PlotlyChart'

export default function AnomalyScoreChart({ history }: { history: AnomalyHistory }) {
  const results = history.results
  if (!results.length) return <p className="text-sm text-slate-400">No eligible inference results in this session yet.</p>
  const times = results.map(result => result.inferred_at)
  const boundaryEnd = times.length > 1 ? times.at(-1)! : new Date(Date.parse(times[0]) + 1000).toISOString()
  const traces: ChartTrace[] = [
    { x: times, y: results.map(result => result.decision_function_score), name: 'Decision score', mode: 'markers', type: 'scatter', line: { color: '#22d3ee' } },
    { x: [times[0], boundaryEnd], y: [0, 0], name: 'Zero boundary', mode: 'lines', type: 'scatter', line: { color: '#fb923c', dash: 'dash' } },
  ]
  return <><p className="mb-2 text-xs text-slate-400">Session {history.session_id?.slice(0, 8) ?? 'None'} · eligible windows only</p><PlotlyChart traces={traces} xTitle="Inference time" yTitle="Decision score" label="Actual anomaly decision score history" /></>
}
