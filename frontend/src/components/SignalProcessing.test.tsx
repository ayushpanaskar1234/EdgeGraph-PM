// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import FFTChart from './FFTChart'
import SignalProcessingPanel from './SignalProcessingPanel'
import type { FFTLatest, FeatureLatest, ProcessingStatus } from '../types/api'

vi.mock('./PlotlyChart', () => ({ default: ({ label }: { label: string }) => <div role="img" aria-label={label} /> }))
afterEach(cleanup)

const spectrum: NonNullable<FFTLatest['spectrum']> = {
  window_id: 'w1', machine_id: 'M01', session_id: 's1', source: 'SIMULATED', scenario: 'NORMAL',
  processed_at: '2026-12-10T00:00:00Z', status: 'READY', historical: false,
  effective_rate_hz: 79, fft_rate_hz: 79, frequency_resolution_hz: 0.5, nyquist_hz: 39.5,
  resampled: true, frequency_hz: [0, 15, 30], amplitude_x_g: [0, 0.2, 0],
  amplitude_y_g: [0, 0.1, 0], amplitude_z_g: [0, 0, 0.1],
  dominant_frequency_x_hz: 15, dominant_frequency_y_hz: 15, dominant_frequency_z_hz: 30,
}

it('shows backend FFT metadata and selected axis, and suppresses stale spectra', () => {
  const result: FFTLatest = { state: 'READY', historical: false, spectrum, reason: null }
  const view = render(<FFTChart result={result} />)
  expect(screen.getByText('Dominant: 15.00 Hz')).toBeTruthy()
  expect(screen.getByText(/Observed 79.0 Hz/)).toBeTruthy()
  expect(screen.getByRole('img', { name: 'FFT amplitude spectrum from backend' })).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: 'FFT axis' }), { target: { value: 'z' } })
  expect(screen.getByText('Dominant: 30.00 Hz')).toBeTruthy()
  view.rerender(<FFTChart result={{ state: 'STALE', historical: false, spectrum, reason: 'Vibration data is stale' }} />)
  expect(screen.getByRole('status').textContent).toContain('FFT unavailable')
  expect(screen.getByRole('status').textContent).toContain('Vibration data is stale')
  expect(screen.queryByRole('img')).toBeNull()
})

it('shows missing features and measured quality without inventing values', () => {
  const processing: ProcessingStatus = {
    implemented: true, state: 'WAITING_FOR_DATA', machine_id: 'M01', session_id: 's1', source: 'SIMULATED',
    window_seconds: 2, update_interval_seconds: 1, min_samples: 64, last_processed_at: null,
    last_ready_window_id: null, quality: null, reason: 'Insufficient vibration samples',
  }
  const features: FeatureLatest = { state: 'WAITING_FOR_DATA', historical: false, window: null, reason: 'Insufficient vibration samples' }
  render(<SignalProcessingPanel processing={processing} features={features} />)
  expect(screen.getByText('Insufficient vibration samples')).toBeTruthy()
  expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(0)
  expect(screen.queryByText('0.000')).toBeNull()
})

it('renders measured features, observed rate and timing warning', () => {
  const quality = {
    status: 'RESAMPLED' as const, target_rate_hz: 100, effective_rate_hz: 79, fft_rate_hz: 79,
    sample_count: 159, observed_duration_s: 2, median_interval_ms: 13, min_interval_ms: 8,
    max_interval_ms: 23, interval_std_ms: 3, relative_jitter: 0.23, largest_gap_ms: 23,
    resampled: true, warnings: ['Moderate timing irregularity; linear interpolation used for FFT'],
  }
  const processing: ProcessingStatus = {
    implemented: true, state: 'READY', machine_id: 'M01', session_id: 's1', source: 'SIMULATED',
    window_seconds: 2, update_interval_seconds: 1, min_samples: 64,
    last_processed_at: '2026-12-10T00:00:00Z', last_ready_window_id: 'w1', quality, reason: null,
  }
  const axis = { mean_g: 0, std_g: 0.1, raw_rms_g: 0.1, dynamic_rms_g: 0.1,
    peak_to_peak_g: 0.3, max_abs_dynamic_g: 0.2, dominant_frequency_hz: 15 }
  const features: FeatureLatest = {
    state: 'READY', historical: false, reason: null, window: {
      feature_schema_version: 1, window_id: 'w1', machine_id: 'M01', session_id: 's1',
      source: 'SIMULATED', scenario: 'NORMAL', start_ts_ms: 0, end_ts_ms: 2000,
      processed_at: '2026-12-10T00:00:00Z', status: 'READY', historical: false, quality,
      x: axis, y: axis, z: axis, combined_dynamic_rms_g: 0.173, temperature_c: 30,
      temperature_freshness: 'FRESH', temperature_trend_c_per_min: null,
      model_feature_columns: [], model_feature_values: [], feature_ready: true, reason: null,
    },
  }
  render(<SignalProcessingPanel processing={processing} features={features} />)
  expect(screen.getByText('0.173 g')).toBeTruthy()
  expect(screen.getAllByText('79.0 Hz')).toHaveLength(2)
  expect(screen.getByText('Moderate timing irregularity; linear interpolation used for FFT')).toBeTruthy()
  expect(screen.getByText('Unavailable °C/min')).toBeTruthy()
})
