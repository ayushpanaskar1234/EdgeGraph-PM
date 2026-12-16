import { useState } from 'react'
import type { FFTLatest } from '../types/api'
import PlotlyChart, { type ChartTrace } from './PlotlyChart'
import EmptyState from './ui/EmptyState'

export default function FFTChart({ result }: { result: FFTLatest }) {
  const [axis, setAxis] = useState<'x' | 'y' | 'z'>('x')
  const fft = result.spectrum
  if (!fft || result.state === 'INVALID_SAMPLING' || result.state === 'INVALID_DATA' || result.state === 'SCENARIO_TRANSITION' || result.state === 'STALE') {
    return <EmptyState title="FFT unavailable">{result.reason ?? result.state.replaceAll('_', ' ').toLowerCase()}. Wait for a valid vibration feature window from the current session.</EmptyState>
  }
  const amplitude = axis === 'x' ? fft.amplitude_x_g : axis === 'y' ? fft.amplitude_y_g : fft.amplitude_z_g
  const dominant = axis === 'x' ? fft.dominant_frequency_x_hz : axis === 'y' ? fft.dominant_frequency_y_hz : fft.dominant_frequency_z_hz
  const traces: ChartTrace[] = [{ x: fft.frequency_hz, y: amplitude, name: axis.toUpperCase(), mode: 'lines', type: 'scatter', line: { color: '#22d3ee' } }]
  return <><div className="mb-3 flex flex-wrap items-center gap-4 text-sm"><label>Axis <select aria-label="FFT axis" value={axis} onChange={e => setAxis(e.target.value as 'x' | 'y' | 'z')} className="ml-2 rounded border border-slate-600 bg-slate-900 px-2 py-1"><option value="x">X</option><option value="y">Y</option><option value="z">Z</option></select></label><span>Dominant: {dominant === null ? 'Unavailable' : `${dominant.toFixed(2)} Hz`}</span></div><PlotlyChart traces={traces} xTitle="Frequency (Hz)" yTitle="Amplitude (g)" label="FFT amplitude spectrum from backend" /><p className="mt-2 text-xs text-slate-400">Observed {fft.effective_rate_hz.toFixed(1)} Hz · FFT {fft.fft_rate_hz.toFixed(1)} Hz · Resolution {fft.frequency_resolution_hz.toFixed(2)} Hz · {fft.resampled ? 'Resampled' : 'No resampling'}</p></>
}
