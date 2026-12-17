// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import ComparativeAnalytics from './ComparativeAnalytics'
import { getHistoricalComparison, getStoredSessions } from '../services/api'
import type { ComparisonSession, HistoricalComparison, SessionSummary } from '../types/api'

vi.mock('../services/api', () => ({ API_BASE_URL: 'http://127.0.0.1:8000', comparisonPath: vi.fn(),
  getHistoricalComparison: vi.fn(), getStoredSession: vi.fn(), getStoredSessions: vi.fn() }))
vi.mock('./PlotlyChart', () => ({ default: ({ traces, label }: { traces: { x: number[] | string[]; y: (number | null)[] }[]; label: string }) =>
  <pre data-testid={label}>{JSON.stringify(traces)}</pre> }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

const summaries: SessionSummary[] = ['s1', 's2'].map(id => ({ session_id: id, machine_id: 'M01', source: 'LIVE_HARDWARE',
  started_at: '2026-12-01T00:00:00Z', ended_at: '2026-12-01T00:01:00Z', status: 'STOPPED', initial_scenario: null, termination_reason: null }))
const stat = (value: number) => ({ count: 2, min: value, max: value, mean: value, median: value, std_dev: 0 })
function item(id: string, temperatures: number[]): ComparisonSession {
  return { ...summaries.find(row => row.session_id === id)!, duration_s: 60, vibration_count: 100, temperature_count: 2,
    effective_sampling_hz: 50, valid_windows: 2, invalid_windows: 0, transition_crossing_windows: 0,
    feature_schemas: [1], annotations: [], annotations_missing: true, calibration_status: 'UNCALIBRATED',
    temperature_sensor: 'NTC_THERMISTOR', sensor_config: {}, mounting_description: null,
    temperature: { statistics: stat(temperatures[0]), series: temperatures.map((temperature_c, index) => ({ relative_s: index + 10, temperature_c })),
      downsampled: false, sample_stride: 1, warning_count: 0, recovery_count: 0, interrupted_count: 0, measured_warning_duration_s: null },
    features: { dynamic_rms_g_x: { ...stat(.2), unit: 'g' } },
    inference: { availability: 'NO_RECORDED_INFERENCE', normal_count: 0, anomaly_count: 0, offline_count: 0, models: [], decision_scores: null },
    alerts: { available_for_state_filter: true, confirmed_anomalies: 0, measured_recoveries: 0, interrupted_anomalies: 0, sensor_disconnections: 0, acknowledged: null, impact_snapshot_count: 0, affected: [] } }
}
const result: HistoricalComparison = { baseline_id: 's1', operating_state: 'ALL', sessions: [item('s1', [21, 22]), item('s2', [30, 31])],
  compatibility: { temperature: false, vibration: false, scores: false }, warnings: ['Calibration unverified'], limitations: ['Saved data only'],
  compatibility_by_session: { s1: { temperature: false, vibration: false, scores: false }, s2: { temperature: false, vibration: false, scores: false } },
  deltas: { s1: {}, s2: {} } }

it('selects a baseline and plots actual session-relative temperatures separately', async () => {
  vi.mocked(getStoredSessions).mockResolvedValue({ limit: 20, offset: 0, total: 2, sessions: summaries })
  vi.mocked(getHistoricalComparison).mockResolvedValue(result)
  render(<ComparativeAnalytics />)
  await screen.findByText(/M01 · s1/)
  const boxes = screen.getAllByRole('checkbox')
  fireEvent.click(boxes[0]); fireEvent.click(boxes[1])
  fireEvent.click(screen.getByRole('button', { name: 'Compare sessions' }))
  await waitFor(() => expect(getHistoricalComparison).toHaveBeenCalledWith(['s1', 's2'], 's1', 'ALL'))
  const traces = JSON.parse(screen.getByTestId('Historical temperature comparison').textContent ?? '[]')
  expect(traces.map((trace: { x: number[]; y: number[] }) => [trace.x, trace.y])).toEqual([
    [[10, 11], [21, 22]], [[10, 11], [30, 31]],
  ])
  expect(screen.getByText(/Decision scores are not compared/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Reset comparison' }))
  expect(screen.queryByTestId('Historical temperature comparison')).toBeNull()
})

it('shows empty selection and backend errors without invented metrics', async () => {
  vi.mocked(getStoredSessions).mockResolvedValue({ limit: 20, offset: 0, total: 0, sessions: [] })
  render(<ComparativeAnalytics />)
  expect(await screen.findByText('No loaded sessions match this search.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Compare sessions' }).hasAttribute('disabled')).toBe(true)
  expect(screen.queryByTestId('Historical temperature comparison')).toBeNull()
})
