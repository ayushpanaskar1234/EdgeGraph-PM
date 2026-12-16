import type { TemperatureAdvisory, TemperatureRecord } from '../types/api'
import PlotlyChart, { type ChartShape, type ChartTrace } from './PlotlyChart'
import { useNotificationEvents } from './notifications/NotificationProvider'
import EmptyState from './ui/EmptyState'

export default function TemperatureChart({ records, advisory, live = false }: { records: TemperatureRecord[]; advisory?: TemperatureAdvisory | null; live?: boolean }) {
  const events = useNotificationEvents()
  if (records.length < 2) return <EmptyState title="Temperature history unavailable">Waiting for at least two readings from the current session.</EmptyState>
  const traces: ChartTrace[] = [{
    x: records.map(r => r.ts_ms / 1000), y: records.map(r => r.temp_c),
    name: 'Temperature', mode: 'lines', type: 'scatter', line: { color: '#fb923c', width: 2 },
  }]
  const configured = live && advisory?.state !== 'NOT_CONFIGURED' && advisory?.warning_threshold_c != null && advisory.clear_threshold_c != null && advisory.session_id === records.at(-1)?.session_id
  if (configured) {
    const x = [records[0].ts_ms / 1000, records.at(-1)!.ts_ms / 1000]
    traces.push({ x, y: [advisory.warning_threshold_c!, advisory.warning_threshold_c!], name: `Warning ${advisory.warning_threshold_c} °C`, mode: 'lines', type: 'scatter', line: { color: '#fbbf24', dash: 'dash' } })
    traces.push({ x, y: [advisory.clear_threshold_c!, advisory.clear_threshold_c!], name: `Clearance ${advisory.clear_threshold_c} °C`, mode: 'lines', type: 'scatter', line: { color: '#34d399', dash: 'dash' } })
  }
  const relevant = configured ? events.filter(event => event.session_id === advisory.session_id && ['TEMPERATURE_WARNING', 'TEMPERATURE_RESOLVED', 'TEMPERATURE_INTERRUPTED'].includes(event.event_type)) : []
  const atEvent = (event: { occurred_at: string; event_type: string }) => {
    const target = Date.parse(event.occurred_at)
    const record = records.reduce((best, item) => Math.abs(Date.parse(item.host_received_at) - target) < Math.abs(Date.parse(best.host_received_at) - target) ? item : best)
    return event.event_type === 'TEMPERATURE_INTERRUPTED' || Math.abs(Date.parse(record.host_received_at) - target) <= 5000 ? record : null
  }
  const markers = relevant.map(event => ({ event, record: atEvent(event) })).filter(item => item.record != null)
  for (const kind of ['TEMPERATURE_WARNING', 'TEMPERATURE_RESOLVED', 'TEMPERATURE_INTERRUPTED'] as const) {
    const values = markers.filter(item => item.event.event_type === kind)
    if (values.length) traces.push({ x: values.map(item => item.record!.ts_ms / 1000), y: values.map(item => item.record!.temp_c),
      name: kind === 'TEMPERATURE_WARNING' ? 'Warning activated' : kind === 'TEMPERATURE_RESOLVED' ? 'Warning resolved' : 'Monitoring interrupted', mode: 'markers', type: 'scatter',
      line: { color: kind === 'TEMPERATURE_WARNING' ? '#f59e0b' : kind === 'TEMPERATURE_RESOLVED' ? '#10b981' : '#94a3b8' },
      text: values.map(item => `${item.event.message} · ${new Date(item.event.occurred_at).toLocaleString()} · ${item.event.source}`) })
  }
  const shapes: ChartShape[] = []
  let start: number | null = null
  for (const item of markers) {
    if (item.event.event_type === 'TEMPERATURE_WARNING') start = item.record!.ts_ms / 1000
    if (['TEMPERATURE_RESOLVED', 'TEMPERATURE_INTERRUPTED'].includes(item.event.event_type) && start != null) { shapes.push({ type: 'rect', xref: 'x', yref: 'paper', x0: start, x1: item.record!.ts_ms / 1000, y0: 0, y1: 1, fillcolor: '#f59e0b', opacity: 0.1, line: { width: 0 } }); start = null }
  }
  if (start != null) shapes.push({ type: 'rect', xref: 'x', yref: 'paper', x0: start, x1: records.at(-1)!.ts_ms / 1000, y0: 0, y1: 1, fillcolor: '#f59e0b', opacity: 0.1, line: { width: 0 } })
  return <PlotlyChart traces={traces} shapes={shapes} xTitle="Source time (s)" yTitle="Temperature (°C)" label="Temperature history from backend" timeControls />
}
