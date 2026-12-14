// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PhysicalDatasetPanel from './PhysicalDatasetPanel'
import { annotatePhysicalState, confirmPhysicalCandidate, getPhysicalCollection } from '../services/api'

vi.mock('../services/api', () => ({ getPhysicalCollection: vi.fn(), annotatePhysicalState: vi.fn(), confirmPhysicalCandidate: vi.fn() }))
const collection = { source: 'LIVE_HARDWARE' as const, session_id: 'physical-1', saved_session: true, has_metadata: true, connection_state: 'RECEIVING_DATA',
  current_state: 'UNKNOWN', duration_seconds: 30, vibration_count: 1500, temperature_count: 30,
  ready_features: 25, invalid_features: 1, eligible_training_windows: 0, effective_rate_hz: 50,
  calibration_status: 'UNCALIBRATED', candidate_normal: false, annotations: [], reference_count: 0,
  progress: 'Training data pending' }
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('blocks disconnected controls and displays physical provenance', async () => {
  vi.mocked(getPhysicalCollection).mockResolvedValue(collection)
  render(<PhysicalDatasetPanel sessionId="physical-1" connected={false} />)
  expect(await screen.findByText('physical-1')).toBeTruthy()
  expect(screen.getByText('UNCALIBRATED')).toBeTruthy()
  expect((screen.getByRole('button', { name: 'Save state annotation' }) as HTMLButtonElement).disabled).toBe(true)
})

it('saves manual state and requires explicit normal confirmation', async () => {
  vi.mocked(getPhysicalCollection).mockResolvedValueOnce(collection).mockResolvedValue({ ...collection,
    current_state: 'STEADY_RUNNING', annotations: [{ state: 'STEADY_RUNNING', effective_ts_ms: 100,
      annotated_at_utc: '2026-12-12T00:00:00Z', note: null }] })
  vi.mocked(annotatePhysicalState).mockResolvedValue({})
  vi.mocked(confirmPhysicalCandidate).mockResolvedValue({})
  render(<PhysicalDatasetPanel sessionId="physical-1" connected />)
  await screen.findByText('physical-1')
  fireEvent.change(screen.getByRole('combobox', { name: 'Observed operating state' }), { target: { value: 'STEADY_RUNNING' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save state annotation' }))
  await waitFor(() => expect(annotatePhysicalState).toHaveBeenCalledWith('physical-1', 'STEADY_RUNNING'))
  const confirm = screen.getByRole('button', { name: 'Confirm candidate normal session' }) as HTMLButtonElement
  expect(confirm.disabled).toBe(true)
  fireEvent.change(screen.getByPlaceholderText('Describe observed normal operation'), { target: { value: 'Observed stable normal run' } })
  fireEvent.change(screen.getByPlaceholderText('Describe actual motor casing mounting'), { target: { value: 'Insulated and secured casing mount' } })
  await waitFor(() => expect(confirm.disabled).toBe(false))
  fireEvent.click(confirm)
  await waitFor(() => expect(confirmPhysicalCandidate).toHaveBeenCalledWith('physical-1', 'Observed stable normal run', 'Insulated and secured casing mount'))
})

it('permits retrospective confirmation after shutdown and disconnection', async () => {
  const recorded = { ...collection, connection_state: 'DISCONNECTED', current_state: 'MOTOR_OFF',
    annotations: [{ state: 'MOTOR_OFF', effective_ts_ms: 100, annotated_at_utc: 'a', note: null },
      { state: 'STEADY_RUNNING', effective_ts_ms: 200, annotated_at_utc: 'b', note: null },
      { state: 'SHUTDOWN', effective_ts_ms: 300, annotated_at_utc: 'c', note: null },
      { state: 'MOTOR_OFF', effective_ts_ms: 400, annotated_at_utc: 'd', note: null }] }
  vi.mocked(getPhysicalCollection).mockResolvedValue(recorded)
  vi.mocked(confirmPhysicalCandidate).mockResolvedValue({})
  render(<PhysicalDatasetPanel sessionId={null} connected />)
  fireEvent.change(screen.getByPlaceholderText('Paste a saved session ID'), { target: { value: 'physical-1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Load session' }))
  await waitFor(() => expect(getPhysicalCollection).toHaveBeenCalledWith('physical-1'))
  expect((screen.getByRole('button', { name: 'Save state annotation' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText('New annotations require this session to be connected and identified.')).toBeTruthy()
  fireEvent.change(screen.getByPlaceholderText('Describe observed normal operation'), { target: { value: 'Observed stable normal run' } })
  fireEvent.change(screen.getByPlaceholderText('Describe actual motor casing mounting'), { target: { value: 'Insulated and secured casing mount' } })
  const button = screen.getByRole('button', { name: 'Confirm candidate normal session' }) as HTMLButtonElement
  await waitFor(() => expect(button.disabled).toBe(false))
  expect(screen.getByText('Ready to confirm this candidate; training eligibility remains separate.')).toBeTruthy()
  expect(confirmPhysicalCandidate).not.toHaveBeenCalled()
  fireEvent.click(button)
  await waitFor(() => expect(confirmPhysicalCandidate).toHaveBeenCalledWith('physical-1', 'Observed stable normal run', 'Insulated and secured casing mount'))
})

it('explains missing saved steady-running annotations', async () => {
  vi.mocked(getPhysicalCollection).mockResolvedValue({ ...collection, current_state: 'MOTOR_OFF' })
  render(<PhysicalDatasetPanel sessionId="physical-1" connected />)
  await screen.findByText('physical-1')
  expect(screen.getByText('A saved STEADY_RUNNING annotation is required.')).toBeTruthy()
  expect((screen.getByRole('button', { name: 'Confirm candidate normal session' }) as HTMLButtonElement).disabled).toBe(true)
})
