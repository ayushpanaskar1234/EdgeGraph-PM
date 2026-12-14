// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PhysicalInferencePanel from './PhysicalInferencePanel'
import type { ModelSelection } from '../types/api'

const fetchAssessment = vi.hoisted(() => vi.fn())
const setMode = vi.hoisted(() => vi.fn())
vi.mock('../services/api', () => ({ getHistoricalPhysicalAssessment: fetchAssessment, setPhysicalExperimentalMode: setMode }))
afterEach(() => { cleanup(); fetchAssessment.mockReset() })

const selection: ModelSelection = {
  source: 'LIVE_HARDWARE', active_model: null, operating_state: 'MOTOR_OFF',
  current_inference_eligible: false, reason: 'Operating state MOTOR_OFF is not STEADY_RUNNING',
  synthetic_model: { state: 'READY', available: true, reason: null, model_id: 'synthetic', model_version: '1', algorithm: 'IsolationForest', trained_at: null, training_provenance: 'SYNTHETIC_DEMONSTRATION', applicability: 'SIMULATED', feature_count: 10, feature_schema_version: 1, training_window_count: 500 },
  experimental_physical_model: { state: 'READY', available: true, reason: null, model_id: 'EXPERIMENTAL_PHYSICAL_VIBRATION', model_version: 'physical-vibration-1', applicability: 'LIVE_HARDWARE', feature_count: 9, feature_names: ['dynamic_rms_x'], training_windows: 166, evaluation_windows: 77, live_inference_enabled: false, live_inference_reason: 'Electrical compatibility unverified' },
}

it('keeps historical physical results and blocked live controls separate', async () => {
  fetchAssessment.mockResolvedValue({ provenance: 'EXPERIMENTAL_PHYSICAL_VIBRATION', assessment_kind: 'HISTORICAL_OFFLINE', source: 'LIVE_HARDWARE', session_id: 'saved-eval', model_version: 'physical-vibration-1', current_inference: false, feature_count: 9, operating_state: 'STEADY_RUNNING', evaluated_windows: 77, normal_predictions: 77, anomaly_predictions: 0, decision_score: { min: .01, max: .13, mean: .07, median: .06 }, results: [], confirmed_events: 0, resolved_events: 0, historical_impact: { availability: 'NO_ACTIVE_IMPACT', affected: [], limitation: 'Not a failure probability' }, limitations: ['Normal-only evaluation'] })
  render(<PhysicalInferencePanel selection={selection} />)
  expect((screen.getByRole('button', { name: 'Enable experimental live mode' }) as HTMLButtonElement).disabled).toBe(true)
  expect(await screen.findByText(/77 windows: 77 NORMAL, 0 ANOMALY/)).toBeTruthy()
  expect(screen.getByText(/historical results, not current LIVE_HARDWARE predictions/)).toBeTruthy()
  expect(screen.getByText('Normal-only evaluation')).toBeTruthy()
})

it('requires session checks before enable and sends explicit enable when confirmed', async () => {
  fetchAssessment.mockRejectedValue(new Error('Saved assessment unavailable'))
  setMode.mockResolvedValue({ enabled: true })
  const checked: ModelSelection = { ...selection, operating_state: 'STEADY_RUNNING',
    experimental_physical_model: { ...selection.experimental_physical_model,
      hardware_verification_status: 'USER_CONFIRMED', live_inference_reason: 'Experimental live physical inference is disabled' } }
  render(<PhysicalInferencePanel selection={checked} />)
  const button = screen.getByRole('button', { name: 'Enable experimental live mode' })
  expect((button as HTMLButtonElement).disabled).toBe(false)
  fireEvent.click(button)
  await waitFor(() => expect(setMode).toHaveBeenCalledWith(true))
})
