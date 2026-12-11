import { useEffect, useRef } from 'react'

export interface ChartTrace {
  x: number[] | string[]
  y: number[]
  name: string
  mode: 'lines' | 'markers'
  type: 'scatter'
  line: { color: string; width?: number; dash?: 'dash' }
}

interface Props {
  traces: ChartTrace[]
  xTitle: string
  yTitle: string
  label: string
}

export default function PlotlyChart({ traces, xTitle, yTitle, label }: Props) {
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
        autosize: true,
      }, { displayModeBar: false, responsive: true })
    }).catch(() => { /* Parent retains data/status; chart remains unavailable. */ })
    return () => {
      cancelled = true
      void import('plotly.js-basic-dist-min').then(({ default: Plotly }) => { if (element) Plotly.purge(element) })
    }
  }, [traces, xTitle, yTitle])
  return <div ref={node} role="img" aria-label={label} className="h-64 w-full" />
}
