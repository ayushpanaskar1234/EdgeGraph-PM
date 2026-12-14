import { useEffect, useRef } from 'react'

export interface ChartTrace {
  x: number[] | string[]
  y: number[]
  name: string
  mode: 'lines' | 'markers'
  type: 'scatter'
  line: { color: string; width?: number; dash?: 'dash' }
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
}

export default function PlotlyChart({ traces, xTitle, yTitle, label, shapes = EMPTY_SHAPES }: Props) {
  const node = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let cancelled = false
    const element = node.current
    if (!element) return
    void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => {
      if (cancelled) return
      return Plotly.react(element, traces, {
        paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
        font: { color: '#cbd5e1', size: 11 },
        margin: { l: 54, r: 12, t: 16, b: 48 },
        xaxis: { title: xTitle, gridcolor: '#334155', zerolinecolor: '#475569' },
        yaxis: { title: yTitle, gridcolor: '#334155', zerolinecolor: '#475569' },
        legend: { orientation: 'h', y: 1.17 }, showlegend: traces.length > 1,
        shapes,
        autosize: true,
      }, { displayModeBar: false, responsive: true })
    }).catch(() => { /* Parent retains data/status; chart remains unavailable. */ })
    return () => { cancelled = true }
  }, [traces, xTitle, yTitle, shapes])
  useEffect(() => {
    const element = node.current
    if (!element) return
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => {
      void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => Plotly.Plots.resize(element)).catch(() => {})
    }) : null
    observer?.observe(element)
    return () => { observer?.disconnect(); void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => Plotly.purge(element)) }
  }, [])
  return <div ref={node} role="img" aria-label={label} className="h-64 min-w-0 w-full" />
}
