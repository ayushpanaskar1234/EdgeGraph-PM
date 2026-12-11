// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import AIMonitoringPanel from './AIMonitoringPanel'
import type { AlertsResponse, AnomalyHistory, AnomalyLatest, AnomalyResult, ModelMetadataResponse, ModelStatus } from '../types/api'

const traceSpy = vi.hoisted(() => vi.fn())
vi.mock('./PlotlyChart', () => ({ default: (props: { traces: unknown[]; label: string }) => { traceSpy(props.traces); return <div role="img" aria-label={props.label} /> } }))
afterEach(() => { cleanup(); traceSpy.mockClear() })

const model: ModelStatus = { state: 'READY', available: true, reason: null, model_id: 'demo', model_version: '1.0.0', algorithm: 'IsolationForest', trained_at: '2026-12-11T00:00:00Z', training_provenance: 'SYNTHETIC_DEMONSTRATION', applicability: 'SIMULATED', feature_count: 10, feature_schema_version: 1, training_window_count: 500 }
const metadata: ModelMetadataResponse = { state: 'READY', reason: null, metadata: { model_id: 'demo', model_version: '1.0.0', trained_at: '2026-12-11T00:00:00Z', training_provenance: 'SYNTHETIC_DEMONSTRATION', applicability: 'SIMULATED', feature_schema_version: 1, feature_names: [], feature_count: 10, training_window_count: 500, evaluation: [{ scenario: 'NORMAL', evaluated: 60, normal_predictions: 59, anomaly_predictions: 1, median_score: 0.1, min_score: -0.01, max_score: 0.2 }], reference: {} } }
const result: AnomalyResult = { window_id: 'w1', machine_id: 'M01', session_id: 's1', source: 'SIMULATED', feature_schema_version: 1, inferred_at: '2026-12-11T00:01:00Z', model_id: 'demo', model_version: '1.0.0', raw_prediction: -1, classification: 'ANOMALY', decision_function_score: -0.1234, decision_boundary: 0, feature_ready: true, historical: false, deviations: [{ feature: 'dynamic_rms_x', observed: 0.4, reference_median: 0.1, reference_q05: 0.08, reference_q95: 0.12, direction: 'ABOVE' }], suggested_inspection: 'Inspect the motor mounting.', event_status: 'CONFIRMED', event_id: 'e1' }
const history: AnomalyHistory = { machine_id: 'M01', session_id: 's1', limit: 100, results: [result] }
const alerts: AlertsResponse = { limit: 100, events: [{ event_id: 'e1', machine_id: 'M01', session_id: 's1', source: 'SIMULATED', first_detected_at: result.inferred_at, confirmed_at: result.inferred_at, last_updated_at: result.inferred_at, resolved_at: null, model_id: 'demo', model_version: '1.0.0', status: 'ACTIVE', resolution_reason: null, latest_score: -0.1234, observed_issues: ['dynamic_rms_x'], suggested_inspection: 'Inspect the motor mounting.' }] }

it('renders actual anomaly, signed score, provenance, event and backend history points', () => {
  const anomaly: AnomalyLatest = { state: 'READY', machine_condition: 'ANOMALY', historical: false, result, reason: null }
  render(<AIMonitoringPanel model={model} metadata={metadata} anomaly={anomaly} history={history} alerts={alerts} />)
  expect(screen.getByText('ANOMALY')).toBeTruthy()
  expect(screen.getByText('-0.1234')).toBeTruthy()
  expect(screen.getByText('SYNTHETIC DEMONSTRATION MODEL')).toBeTruthy()
  expect(screen.getAllByText('Inspect the motor mounting.').length).toBeGreaterThan(0)
  expect(screen.getByText(/Compared with synthetic normal training reference/)).toBeTruthy()
  expect(screen.getByRole('row', { name: /NORMAL 60 59 1/ })).toBeTruthy()
  expect(screen.getByRole('img', { name: 'Actual anomaly decision score history' })).toBeTruthy()
  expect(traceSpy.mock.calls[0][0][0].y).toEqual([-0.1234])
  expect(traceSpy.mock.calls[0][0][1].y).toEqual([0, 0])
})

it('shows normal, unavailable and historical states without inventing a score', () => {
  const normal: AnomalyLatest = { state: 'READY', machine_condition: 'NORMAL', historical: false, result: { ...result, classification: 'NORMAL', raw_prediction: 1, decision_function_score: 0.0345 }, reason: null }
  const view = render(<AIMonitoringPanel model={model} metadata={metadata} anomaly={normal} history={{ ...history, results: [] }} alerts={{ limit: 100, events: [] }} />)
  expect(screen.getAllByText('NORMAL').length).toBeGreaterThan(0)
  expect(screen.getByText('0.0345')).toBeTruthy()
  view.rerender(<AIMonitoringPanel model={{ ...model, state: 'NOT_TRAINED', available: false, reason: 'Run training' }} metadata={{ state: 'NOT_TRAINED', reason: 'Run training', metadata: null }} anomaly={{ state: 'MODEL_UNAVAILABLE', machine_condition: 'MODEL_UNAVAILABLE', historical: false, result: null, reason: 'Run training' }} history={{ ...history, results: [] }} alerts={{ limit: 100, events: [] }} />)
  expect(screen.getByText('MODEL UNAVAILABLE')).toBeTruthy()
  expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(0)
  expect(screen.queryByText('0.0000')).toBeNull()
  view.rerender(<AIMonitoringPanel model={model} metadata={metadata} anomaly={{ state: 'NOT_EVALUATED', machine_condition: 'NOT_EVALUATED', historical: true, result, reason: 'Acquisition stopped' }} history={history} alerts={alerts} />)
  expect(screen.getByText(/Historical result; no current eligible assessment/)).toBeTruthy()
  expect(screen.getByText('Last historical score: -0.1234')).toBeTruthy()
  expect(screen.getByText('NOT EVALUATED')).toBeTruthy()
})
