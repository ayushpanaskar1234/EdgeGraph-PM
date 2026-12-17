import { useEffect, useRef, useState } from 'react'
import { useModalFocus } from './ui/useModalFocus'
import { readPreferences, savePreferences } from '../services/preferences'

export interface ChartTrace {
  x: number[] | string[]
  y: (number | null)[]
  name: string
  mode?: 'lines' | 'markers'
  type: 'scatter' | 'bar'
  line?: { color: string; width?: number; dash?: 'dash' }
  marker?: { color: string }
  text?: string[]
}

export interface ChartShape { type: 'rect'; xref: 'x'; yref: 'paper'; x0: number; x1: number; y0: number; y1: number; fillcolor: string; opacity: number; line: { width: number } }
const EMPTY_SHAPES: ChartShape[] = []

interface Props {
  traces: ChartTrace[]
  xTitle: string
  yTitle: string
  label: string
  shapes?: ChartShape[]
  timeControls?: boolean
}

export default function PlotlyChart({ traces, xTitle, yTitle, label, shapes = EMPTY_SHAPES, timeControls = false }: Props) {
  const node = useRef<HTMLDivElement>(null)
  const chartDialog = useRef<HTMLDivElement>(null)
  const frozen = useRef<{ traces: ChartTrace[]; shapes: ChartShape[] } | null>(null)
  const [paused, setPaused] = useState(false)
  const [rangeSeconds, setRangeSeconds] = useState<number | null>(() => readPreferences(document.documentElement.dataset.userId ?? 'local').chartRangeSeconds)
  const [light, setLight] = useState(() => document.documentElement.dataset.theme === 'light')
  const selectRange = (value: number | null) => { setRangeSeconds(value); const id = document.documentElement.dataset.userId ?? 'local'; savePreferences(id, { ...readPreferences(id), chartRangeSeconds: value }) }
  useEffect(() => { const changed = () => setRangeSeconds(readPreferences(document.documentElement.dataset.userId ?? 'local').chartRangeSeconds); window.addEventListener('edgegraph:preferences', changed); return () => window.removeEventListener('edgegraph:preferences', changed) }, [])
  useEffect(() => { const changed = () => setLight(document.documentElement.dataset.theme === 'light'); window.addEventListener('edgegraph:theme', changed); return () => window.removeEventListener('edgegraph:theme', changed) }, [])
  const [fullscreen, setFullscreen] = useState(false)
  useModalFocus(fullscreen, chartDialog, () => setFullscreen(false))
  const shown = paused && frozen.current ? frozen.current : { traces, shapes }
  const first = shown.traces[0]?.x[0]
  const last = shown.traces[0]?.x.at(-1)
  const duration = typeof first === 'number' && typeof last === 'number' ? Math.max(0, last - first) : 0
  const availableRanges = [10, 30, 60].filter(seconds => duration >= seconds)
  const activeRange = rangeSeconds != null && availableRanges.includes(rangeSeconds) && typeof last === 'number' ? [last - rangeSeconds, last] : undefined
  useEffect(() => {
    let cancelled = false
    const element = node.current
    if (!element) return
    void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => {
      if (cancelled) return
      return Plotly.react(element, shown.traces, {
        paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
        font: { color: light ? '#1e293b' : '#cbd5e1', size: 11 },
        margin: { l: 54, r: 12, t: 16, b: 48 },
        xaxis: { title: xTitle, gridcolor: light ? '#cbd5e1' : '#334155', zerolinecolor: light ? '#94a3b8' : '#475569', range: activeRange, showspikes: true, spikemode: 'across', spikesnap: 'cursor' },
        yaxis: { title: yTitle, gridcolor: light ? '#cbd5e1' : '#334155', zerolinecolor: light ? '#94a3b8' : '#475569', showspikes: true, spikemode: 'across' },
        hovermode: 'x unified', dragmode: 'zoom', barmode: 'group',
        legend: { orientation: 'h', y: 1.17 }, showlegend: shown.traces.length > 1,
        shapes: shown.shapes,
        autosize: true,
      }, { displayModeBar: true, displaylogo: false, responsive: true, modeBarButtonsToRemove: ['toImage', 'sendDataToCloud'] })
    }).catch(() => { /* Parent retains data/status; chart remains unavailable. */ })
    return () => { cancelled = true }
  }, [traces, xTitle, yTitle, shapes, paused, rangeSeconds, fullscreen, light])
  useEffect(() => {
    const element = node.current
    if (!element) return
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => {
      void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => Plotly.Plots.resize(element)).catch(() => {})
    }) : null
    observer?.observe(element)
    return () => { observer?.disconnect(); void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => Plotly.purge(element)) }
  }, [])
  return <div ref={chartDialog} tabIndex={fullscreen ? -1 : undefined} role={fullscreen ? 'dialog' : undefined} aria-modal={fullscreen ? true : undefined} aria-label={fullscreen ? `${label} fullscreen chart` : undefined} className={fullscreen ? 'chart-workspace chart-fullscreen' : 'chart-workspace'}>
    {timeControls && <div className="chart-toolbar" aria-label={`${label} display controls`}><span>Available history: {duration.toFixed(1)} s</span>{availableRanges.map(seconds => <button key={seconds} type="button" aria-pressed={rangeSeconds === seconds} onClick={() => selectRange(seconds)}>Last {seconds}s</button>)}<button type="button" aria-pressed={rangeSeconds === null} onClick={() => selectRange(null)}>All retained</button><button type="button" aria-pressed={paused} onClick={() => { if (!paused) frozen.current = { traces, shapes }; else frozen.current = null; setPaused(!paused) }}>{paused ? 'Resume display' : 'Pause display'}</button></div>}
    <div className="chart-toolbar"><button type="button" onClick={() => setFullscreen(!fullscreen)}>{fullscreen ? 'Exit fullscreen' : 'Fullscreen chart'}</button><span>Use chart toolbar to zoom, pan and reset view</span></div>
    <div ref={node} role="img" aria-label={label} className="h-64 min-w-0 w-full chart-plot" />
    {paused && <p className="text-xs text-amber-200">Display paused. Backend acquisition continues.</p>}
  </div>
}
