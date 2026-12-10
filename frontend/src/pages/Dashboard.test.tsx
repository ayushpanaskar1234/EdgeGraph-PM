// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import Dashboard from './Dashboard'
import { changeScenario, getHealth, getLatest, getLatestFFT, getLatestFeatures, getProcessingStatus, getSystemStatus, getTemperatureHistory, getVibrationHistory, startSimulation, stopSimulation } from '../services/api'
import type { LatestResponse, SystemStatus } from '../types/api'

vi.mock('../services/api', () => ({
  API_BASE_URL: 'http://127.0.0.1:8000',
  getHealth: vi.fn(), getSystemStatus: vi.fn(), getLatest: vi.fn(),
  getProcessingStatus: vi.fn(), getLatestFeatures: vi.fn(), getLatestFFT: vi.fn(), getVibrationHistory: vi.fn(), getTemperatureHistory: vi.fn(),
  startSimulation: vi.fn(), stopSimulation: vi.fn(), changeScenario: vi.fn(),
}))

const status: SystemStatus = {
  api_status: 'ok', selected_source: null, active_data_source: null,
  acquisition_status: 'STOPPED', simulation_status: 'STOPPED', scenario: 'NORMAL', session_id: null,
  hardware_status: 'NOT_IMPLEMENTED', machine_condition: 'NOT_EVALUATED',
  accepted_count: 0, rejected_count: 0, latest_vibration_at: null, latest_temperature_at: null,
  vibration_freshness: 'NO_DATA', temperature_freshness: 'NO_DATA', error: null,
}
const empty: LatestResponse = {
  machine_id: 'M01', session_id: null, source: null, vibration: null, temperature: null,
  acquisition_status: 'STOPPED', vibration_freshness: 'NO_DATA', temperature_freshness: 'NO_DATA',
  scenario: null, machine_condition: 'NOT_EVALUATED',
}

beforeEach(() => {
  vi.mocked(getHealth).mockResolvedValue({ status: 'ok', service: 'EdgeGraph-PM', version: '0.1.0' })
  vi.mocked(getSystemStatus).mockResolvedValue(status)
  vi.mocked(getLatest).mockResolvedValue(empty)
  vi.mocked(getProcessingStatus).mockResolvedValue({ implemented: true, state: 'NOT_RUNNING', machine_id: null, session_id: null, source: null, window_seconds: 2, update_interval_seconds: 1, min_samples: 64, last_processed_at: null, last_ready_window_id: null, quality: null, reason: null })
  vi.mocked(getLatestFeatures).mockResolvedValue({ state: 'NOT_RUNNING', historical: false, window: null, reason: 'Acquisition stopped' })
  vi.mocked(getLatestFFT).mockResolvedValue({ state: 'NOT_RUNNING', historical: false, spectrum: null, reason: 'Acquisition stopped' })
  vi.mocked(getVibrationHistory).mockResolvedValue({ machine_id: 'M01', session_id: null, source: null, record_type: 'vibration', limit: 200, records: [] })
  vi.mocked(getTemperatureHistory).mockResolvedValue({ machine_id: 'M01', session_id: null, source: null, record_type: 'temperature', limit: 60, records: [] })
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('simulation dashboard', () => {
  it('starts through the real API client and never fills missing readings with zero', async () => {
    vi.mocked(startSimulation).mockResolvedValue({ running: true, scenario: 'NORMAL', session_id: 's1', selected_source: 'SIMULATED', vibration_target_hz: 100, temperature_target_hz: 1, error: null })
    render(<Dashboard />)
    const start = await screen.findByRole('button', { name: 'Start Simulation' })
    await waitFor(() => expect((start as HTMLButtonElement).disabled).toBe(false))
    expect(screen.queryByText('0.000')).toBeNull()
    expect(screen.queryByText('SIMULATED DATA')).toBeNull()
    fireEvent.click(start)
    await waitFor(() => expect(startSimulation).toHaveBeenCalledWith('NORMAL'))
  })

  it('labels retained simulated data as historical when acquisition is stopped', async () => {
    vi.mocked(getLatest).mockResolvedValue({ ...empty, session_id: 's1', source: 'SIMULATED', vibration: {
      record_id: 'r1', version: 1, type: 'vibration', machine_id: 'M01', session_id: 's1', source: 'SIMULATED', ts_ms: 1,
      host_received_at: '2026-12-10T00:00:00Z', scenario: 'NORMAL', ax_g: 0.1, ay_g: 0.2, az_g: 1.0,
    } })
    render(<Dashboard />)
    expect(await screen.findByText('SIMULATED DATA')).toBeTruthy()
    expect(screen.getByText('Historical; acquisition stopped')).toBeTruthy()
  })

  it('shows disconnected status and hides prior values on API failure', async () => {
    vi.mocked(getHealth).mockRejectedValue(new TypeError('Failed to fetch'))
    render(<Dashboard />)
    expect((await screen.findByRole('alert')).textContent).toContain('Failed to fetch')
    expect(screen.getByText('Simulation unavailable')).toBeTruthy()
    expect(screen.getByText('Backend unavailable; readings are not live.')).toBeTruthy()
    expect(screen.queryByText('0.000')).toBeNull()
    expect((screen.getByRole('button', { name: 'Start Simulation' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('uses client methods for scenario changes and stopping', async () => {
    const running = { ...status, acquisition_status: 'RUNNING' as const, simulation_status: 'RUNNING' as const, scenario: 'NORMAL' as const, session_id: 's1', active_data_source: 'SIMULATED' as const }
    vi.mocked(getSystemStatus).mockResolvedValue(running)
    vi.mocked(changeScenario).mockResolvedValue({ running: true, scenario: 'ABNORMAL_VIBRATION', session_id: 's1', selected_source: 'SIMULATED', vibration_target_hz: 100, temperature_target_hz: 1, error: null })
    vi.mocked(stopSimulation).mockResolvedValue({ running: false, scenario: 'NORMAL', session_id: 's1', selected_source: 'SIMULATED', vibration_target_hz: 100, temperature_target_hz: 1, error: null })
    render(<Dashboard />)
    const stop = await screen.findByRole('button', { name: 'Stop Simulation' })
    await waitFor(() => expect((stop as HTMLButtonElement).disabled).toBe(false))
    fireEvent.change(screen.getByRole('combobox', { name: 'Scenario' }), { target: { value: 'ABNORMAL_VIBRATION' } })
    await waitFor(() => expect(changeScenario).toHaveBeenCalledWith('ABNORMAL_VIBRATION'))
    await waitFor(() => expect((stop as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(stop)
    await waitFor(() => expect(stopSimulation).toHaveBeenCalled())
  })
})
