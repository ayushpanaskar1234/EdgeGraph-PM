// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import Dashboard from './Dashboard'
import { changeScenario, getAlerts, getAnomalyHistory, getDatabaseStatus, getGraph, getHealth, getLatest, getLatestAnomaly, getLatestFFT, getLatestFeatures, getModelMetadata, getModelStatus, getModelSelection, getProcessingStatus, getSimulationStatus, getSystemStatus, getTemperatureHistory, getVibrationHistory, startSimulation, stopSimulation } from '../services/api'
import type { LatestResponse, SystemStatus } from '../types/api'

vi.mock('../services/api', () => ({
  API_BASE_URL: 'http://127.0.0.1:8000',
  getHealth: vi.fn(), getSystemStatus: vi.fn(), getLatest: vi.fn(), getSimulationStatus: vi.fn(),
  getProcessingStatus: vi.fn(), getLatestFeatures: vi.fn(), getLatestFFT: vi.fn(), getVibrationHistory: vi.fn(), getTemperatureHistory: vi.fn(),
  getModelStatus: vi.fn(), getModelSelection: vi.fn(), getModelMetadata: vi.fn(), getLatestAnomaly: vi.fn(), getAnomalyHistory: vi.fn(), getAlerts: vi.fn(), getGraph: vi.fn(), getGraphTraversal: vi.fn(), getDatabaseStatus: vi.fn(),
  getReplayStatus: vi.fn().mockResolvedValue({ state: 'STOPPED', original_session_id: null }),
  startSimulation: vi.fn(), stopSimulation: vi.fn(), changeScenario: vi.fn(),
  getPhysicalTemperatureConfig: vi.fn().mockResolvedValue({ enabled: false, warning_threshold_c: null, clear_threshold_c: null, provenance: 'EXPERIMENTAL — UNCALIBRATED TEMPERATURE' }),
  setPhysicalTemperatureConfig: vi.fn(),
  getLiveNotifications: vi.fn().mockResolvedValue({ events: [] }),
}))
vi.mock('../components/MachineGraphPanel', () => ({ default: () => <section>Machine Dependency Network</section> }))
vi.mock('../components/PersistencePanel', () => ({ default: () => <section>SQLite persistence</section> }))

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
  vi.mocked(getModelStatus).mockResolvedValue({ state: 'NOT_TRAINED', available: false, reason: 'Run training', model_id: null, model_version: null, algorithm: null, trained_at: null, training_provenance: null, applicability: null, feature_count: null, feature_schema_version: null, training_window_count: null })
  vi.mocked(getModelSelection).mockResolvedValue({ source: null, active_model: null, synthetic_model: { state: 'NOT_TRAINED', available: false, reason: 'Run training', model_id: null, model_version: null, algorithm: null, trained_at: null, training_provenance: null, applicability: null, feature_count: null, feature_schema_version: null, training_window_count: null }, experimental_physical_model: { state: 'NOT_TRAINED', available: false, reason: 'Missing', model_id: null, model_version: null, applicability: 'LIVE_HARDWARE', feature_count: 9, feature_names: [], training_windows: null, evaluation_windows: null, live_inference_enabled: false, live_inference_reason: 'Hardware unverified' }, operating_state: 'UNKNOWN', current_inference_eligible: false, reason: 'No active source' })
  vi.mocked(getModelMetadata).mockResolvedValue({ state: 'NOT_TRAINED', reason: 'Run training', metadata: null })
  vi.mocked(getLatestAnomaly).mockResolvedValue({ state: 'NOT_EVALUATED', machine_condition: 'NOT_EVALUATED', historical: false, result: null, reason: 'Acquisition stopped' })
  vi.mocked(getAnomalyHistory).mockResolvedValue({ machine_id: 'M01', session_id: null, limit: 100, results: [] })
  vi.mocked(getAlerts).mockResolvedValue({ limit: 100, events: [] })
  vi.mocked(getDatabaseStatus).mockResolvedValue({ state: 'AVAILABLE', available: true, initialized: true, schema_version: 1, writer_running: true, pending_operations: 0, persisted_sensor_records: 0, persisted_operations: 0, failed_operations: 0, dropped_records: 0, write_batches: 0, maximum_queue_depth: 0, last_successful_write: null, last_error: null })
  vi.mocked(getSimulationStatus).mockResolvedValue({ running: false, scenario: 'NORMAL', session_id: null, selected_source: null, vibration_target_hz: 100, temperature_target_hz: 1, error: null })
  vi.mocked(getGraph).mockResolvedValue({ graph_id: 'demo', graph_version: '1', nodes: [], edges: [], evaluated_at: '2026-12-11T00:00:00Z', historical: false, assumption: 'Demo', impact: { availability: 'UNAVAILABLE', reason: 'Stopped', source_machine_id: 'M01', machine_condition: 'NOT_EVALUATED', event_id: null, event_status: null, source: null, session_id: null, evaluated_at: '2026-12-11T00:00:00Z', historical: false, affected: [], limitation: 'Demo' } })
})
afterEach(() => { cleanup(); window.history.replaceState(null, '', '/'); vi.clearAllMocks() })

describe('simulation dashboard', () => {
  it('keeps viewer simulation controls disabled', async () => {
    render(<Dashboard authUser={{ full_name: 'Viewer', email: 'viewer@example.com', role: 'VIEWER' }} onLogout={() => {}} />)
    const start = await screen.findByRole('button', { name: 'Start Simulation' })
    expect((start as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: 'Stop Simulation' }) as HTMLButtonElement).disabled).toBe(true)
  })
  it('labels a hardware source and prevents starting simulation concurrently', async () => {
    vi.mocked(getSystemStatus).mockResolvedValue({ ...status, selected_source: 'LIVE_HARDWARE', active_data_source: 'LIVE_HARDWARE', acquisition_status: 'RUNNING', hardware_status: 'RECEIVING_DATA', session_id: 'physical-session' })
    vi.mocked(getLatest).mockResolvedValue({ ...empty, source: 'LIVE_HARDWARE', session_id: 'physical-session', acquisition_status: 'RUNNING' })
    render(<Dashboard />)
    expect(await screen.findByText('LIVE HARDWARE DATA')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Start Simulation' }) as HTMLButtonElement).disabled).toBe(true)
    expect(startSimulation).not.toHaveBeenCalled()
  })
  it('navigates all seven routes without changing acquisition or starting a session', async () => {
    render(<Dashboard />)
    await screen.findByRole('button', { name: 'Start Simulation' })
    const nav = screen.getByRole('navigation', { name: 'Primary navigation' })
    for (const title of ['Live Monitoring', 'Signal Analysis', 'AI Diagnostics', 'Machine Network', 'Alerts & History', 'System Settings', 'Overview']) {
      fireEvent.click(within(nav).getByRole('link', { name: title }))
      expect(screen.getByRole('heading', { level: 1, name: title })).toBeTruthy()
    }
    expect(startSimulation).not.toHaveBeenCalled()
    expect(stopSimulation).not.toHaveBeenCalled()
  })

  it('collapses and restores the sidebar without losing navigation', async () => {
    render(<Dashboard />)
    await screen.findByRole('button', { name: 'Collapse sidebar' })
    fireEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    expect(document.querySelector('.app-frame')?.classList.contains('sidebar-collapsed')).toBe(true)
    fireEvent.click(screen.getByRole('link', { name: 'Live Monitoring' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Live Monitoring' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Expand sidebar' }))
    expect(document.querySelector('.app-frame')?.classList.contains('sidebar-collapsed')).toBe(false)
  })
  it('opens the compact system and profile menus without losing route state', async () => {
    render(<Dashboard authUser={{ full_name: 'Viewer', email: 'viewer@example.com', role: 'VIEWER' }} onLogout={() => {}} />)
    await screen.findByRole('heading', { level: 1, name: 'Overview' })
    fireEvent.click(screen.getByLabelText('System status'))
    expect(screen.getByText('System status')).toBeTruthy()
    fireEvent.click(screen.getByText('Viewer', { selector: '.shell-profile-name' }))
    expect(screen.getByText('VIEWER access')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeTruthy()
  })
  it('keeps viewer-only settings categories and the system status available', async () => {
    render(<Dashboard authUser={{ full_name: 'Viewer', email: 'viewer@example.com', role: 'VIEWER' }} />)
    fireEvent.click(screen.getByRole('link', { name: 'System Settings' }))
    const categories = await screen.findByRole('navigation', { name: 'Settings categories' })
    expect(within(categories).getByRole('button', { name: 'System information' })).toBeTruthy()
    expect(within(categories).queryByRole('button', { name: 'Hardware connection' })).toBeNull()
    fireEvent.click(within(categories).getByRole('button', { name: 'System information' }))
    expect(await screen.findByText('http://127.0.0.1:8000')).toBeTruthy()
  })
  it('keeps unsaved dataset descriptions while changing settings categories', async () => {
    render(<Dashboard />)
    fireEvent.click(screen.getByRole('link', { name: 'System Settings' }))
    const categories = await screen.findByRole('navigation', { name: 'Settings categories' })
    fireEvent.click(within(categories).getByRole('button', { name: 'Physical dataset collection' }))
    const description = screen.getByLabelText('Normal operating conditions confirmed by you') as HTMLInputElement
    fireEvent.change(description, { target: { value: 'Observed stable run with no load' } })
    fireEvent.click(within(categories).getByRole('button', { name: 'General' }))
    fireEvent.click(within(categories).getByRole('button', { name: 'Physical dataset collection' }))
    expect(description.value).toBe('Observed stable run with no load')
  })

  it('does not display a previous session reading as current', async () => {
    vi.mocked(getSystemStatus).mockResolvedValue({ ...status, acquisition_status: 'RUNNING', simulation_status: 'RUNNING', session_id: 'new', active_data_source: 'SIMULATED' })
    vi.mocked(getLatest).mockResolvedValue({ ...empty, session_id: 'old', source: 'SIMULATED', vibration_freshness: 'FRESH', vibration: {
      record_id: 'old-record', version: 1, type: 'vibration', machine_id: 'M01', session_id: 'old', source: 'SIMULATED', ts_ms: 1,
      host_received_at: '2026-12-11T00:00:00Z', scenario: 'NORMAL', ax_g: 9.876, ay_g: 8.765, az_g: 7.654,
    } })
    render(<Dashboard />)
    fireEvent.click(screen.getByRole('link', { name: 'Live Monitoring' }))
    expect(await screen.findByRole('heading', { name: 'Latest M01 readings' })).toBeTruthy()
    await waitFor(() => expect(screen.getAllByText('RUNNING').length).toBeGreaterThan(0))
    expect(screen.queryByText('9.876')).toBeNull()
  })

  it('shows actual settings and keeps unsupported sources unavailable', async () => {
    render(<Dashboard />)
    fireEvent.click(screen.getByRole('link', { name: 'System Settings' }))
    expect(await screen.findByText('LIVE_HARDWARE')).toBeTruthy()
    expect(screen.getAllByText('Not implemented').length).toBeGreaterThan(0)
    expect(screen.getByText('NTC serial ingestion verified; temperature calibration pending')).toBeTruthy()
    expect(screen.getByText('http://127.0.0.1:8000')).toBeTruthy()
  })

  it('requests FFT only on the analysis route and supports mobile navigation', async () => {
    render(<Dashboard />)
    await waitFor(() => expect(getHealth).toHaveBeenCalled())
    expect(getLatestFFT).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Toggle navigation' }))
    const mobile = screen.getByRole('navigation', { name: 'Mobile navigation' })
    fireEvent.click(within(mobile).getByRole('link', { name: 'Signal Analysis' }))
    await waitFor(() => expect(getLatestFFT).toHaveBeenCalled())
    expect(screen.getByRole('heading', { level: 1, name: 'Signal Analysis' })).toBeTruthy()
    expect(screen.queryByRole('navigation', { name: 'Mobile navigation' })).toBeNull()
  })

  it('disables a pending start to avoid duplicate requests', async () => {
    let confirm!: (value: Awaited<ReturnType<typeof startSimulation>>) => void
    vi.mocked(startSimulation).mockImplementation(() => new Promise(resolve => { confirm = resolve }))
    render(<Dashboard />)
    const start = await screen.findByRole('button', { name: 'Start Simulation' })
    await waitFor(() => expect((start as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(start)
    expect((start as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(start)
    expect(startSimulation).toHaveBeenCalledTimes(1)
    confirm({ running: true, scenario: 'NORMAL', session_id: 's1', selected_source: 'SIMULATED', vibration_target_hz: 100, temperature_target_hz: 1, error: null })
    await waitFor(() => expect((start as HTMLButtonElement).disabled).toBe(false))
  })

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
    vi.mocked(getSystemStatus).mockResolvedValue({ ...status, session_id: 's1', selected_source: 'SIMULATED' })
    vi.mocked(getLatest).mockResolvedValue({ ...empty, session_id: 's1', source: 'SIMULATED', vibration: {
      record_id: 'r1', version: 1, type: 'vibration', machine_id: 'M01', session_id: 's1', source: 'SIMULATED', ts_ms: 1,
      host_received_at: '2026-12-10T00:00:00Z', scenario: 'NORMAL', ax_g: 0.1, ay_g: 0.2, az_g: 1.0,
    } })
    render(<Dashboard />)
    fireEvent.click(screen.getByRole('link', { name: 'Live Monitoring' }))
    expect(await screen.findByText('Historical; acquisition stopped')).toBeTruthy()
    expect(screen.getAllByText('SIMULATED').length).toBeGreaterThan(0)
  })

  it('shows disconnected status and hides prior values on API failure', async () => {
    vi.mocked(getHealth).mockRejectedValue(new TypeError('Failed to fetch'))
    render(<Dashboard />)
    expect((await screen.findByRole('alert')).textContent).toContain('Failed to fetch')
    expect(screen.getAllByText('API Disconnected').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('link', { name: 'Live Monitoring' }))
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
