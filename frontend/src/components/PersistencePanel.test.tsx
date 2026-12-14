// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PersistencePanel from './PersistencePanel'
import { getNotificationHistory, getStoredAlerts, getStoredFeatures, getStoredImpact, getStoredInferences, getStoredReadings, getStoredSession, getStoredSessions } from '../services/api'
import type { DatabaseStatus, LiveNotification } from '../types/api'

vi.mock('../services/api', () => ({ getNotificationHistory: vi.fn(), getStoredAlerts: vi.fn(), getStoredFeatures: vi.fn(), getStoredImpact: vi.fn(), getStoredInferences: vi.fn(), getStoredReadings: vi.fn(), getStoredSession: vi.fn(), getStoredSessions: vi.fn() }))
vi.mock('./VibrationChart', () => ({ default: ({ records }: { records: unknown[] }) => <p>Vibration chart records {records.length}</p> }))
vi.mock('./TemperatureChart', () => ({ default: ({ records }: { records: unknown[] }) => <p>Temperature chart records {records.length}</p> }))
vi.mock('./AnomalyScoreChart', () => ({ default: ({ history }: { history: { results: unknown[] } }) => <p>Score chart results {history.results.length}</p> }))

const database: DatabaseStatus = { state: 'AVAILABLE', available: true, initialized: true, schema_version: 1, writer_running: true, pending_operations: 2, persisted_sensor_records: 140, persisted_operations: 145, failed_operations: 0, dropped_records: 0, write_batches: 3, maximum_queue_depth: 30, last_successful_write: '2026-12-11T00:00:00Z', last_error: null }
const session = { session_id: 's1', machine_id: 'M01', source: 'SIMULATED' as const, started_at: '2026-12-11T00:00:00Z', ended_at: '2026-12-11T00:01:00Z', status: 'STOPPED' as const, initial_scenario: 'NORMAL' as const, termination_reason: 'Acquisition stopped' }

beforeEach(() => {
  vi.mocked(getNotificationHistory).mockResolvedValue({ total: 0, events: [] })
  vi.mocked(getStoredSessions).mockResolvedValue({ limit: 20, offset: 0, total: 1, sessions: [session] })
  vi.mocked(getStoredSession).mockResolvedValue({ ...session, historical: true, vibration_count: 2, temperature_count: 1, feature_count: 1, inference_count: 1, event_count: 1 })
  vi.mocked(getStoredReadings).mockImplementation(async (_id, type) => ({ session_id: 's1', source: 'SIMULATED', historical: true, record_type: type, limit: 200, offset: 0, total: type === 'vibration' ? 2 : 1, records: type === 'vibration' ? [{ record_id: 'r1', source: 'SIMULATED' }, { record_id: 'r2', source: 'SIMULATED' }] : [{ record_id: 't1', source: 'SIMULATED' }] } as never))
  vi.mocked(getStoredFeatures).mockResolvedValue({ session_id: 's1', source: 'SIMULATED', historical: true, limit: 100, offset: 0, total: 0, windows: [] })
  vi.mocked(getStoredInferences).mockResolvedValue({ session_id: 's1', source: 'SIMULATED', historical: true, limit: 100, offset: 0, total: 0, results: [] })
  vi.mocked(getStoredAlerts).mockResolvedValue({ limit: 20, offset: 0, total: 0, historical: true, events: [] })
  vi.mocked(getStoredImpact).mockResolvedValue({ event_id: 'e1', historical: true, snapshots: [] })
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('shows actual status and loads bounded historical charts after session selection', async () => {
  render(<PersistencePanel database={database} />)
  fireEvent.change(screen.getByRole('combobox', { name: 'History source' }), { target: { value: 'LIVE_HARDWARE' } })
  await waitFor(() => expect(getStoredSessions).toHaveBeenCalledWith(0, 'LIVE_HARDWARE', ''))
  expect(screen.getByText('AVAILABLE')).toBeTruthy()
  expect(screen.getByText(/Saved sensor records this run: 140/)).toBeTruthy()
  fireEvent.click(await screen.findByText(/M01 · s1 · SIMULATED · STOPPED/))
  expect(await screen.findByText('HISTORICAL DATA · SIMULATED')).toBeTruthy()
  expect(screen.getByText('Vibration chart records 2')).toBeTruthy()
  expect(screen.getByText('Temperature chart records 1')).toBeTruthy()
  expect(screen.getByText('Score chart results 0')).toBeTruthy()
  expect(getStoredReadings).toHaveBeenCalledWith('s1', 'vibration', 200, 0)
})

it('shows degraded storage and does not claim unsaved data was persisted', () => {
  render(<PersistencePanel database={{ ...database, state: 'DEGRADED', dropped_records: 3, last_error: 'Queue full' }} />)
  expect(screen.getByRole('alert').textContent).toContain('Some live data may not be saved')
  expect(screen.getByText(/Dropped: 3/)).toBeTruthy()
})

it('renders saved event and historical impact after selection', async () => {
  const event = { event_id: 'e1', machine_id: 'M01', session_id: 's1', source: 'SIMULATED' as const, first_detected_at: '2026-12-11T00:00:00Z', confirmed_at: '2026-12-11T00:00:02Z', last_updated_at: '2026-12-11T00:00:03Z', resolved_at: null, model_id: 'demo', model_version: '1', status: 'ACTIVE' as const, resolution_reason: null, latest_score: -.1, observed_issues: ['dynamic_rms_x'], suggested_inspection: 'Inspect motor' }
  vi.mocked(getStoredAlerts).mockResolvedValue({ limit: 20, offset: 0, total: 1, historical: true, events: [event] })
  vi.mocked(getStoredImpact).mockResolvedValue({ event_id: 'e1', historical: true, snapshots: [{ snapshot_id: 'e1:ACTIVE', event_id: 'e1', session_id: 's1', source_machine_id: 'M01', source: 'SIMULATED', graph_version: '1.0.0', evaluated_at: '2026-12-11T00:00:02Z', impact_state: 'ACTIVE', historical: true, payload: { historical: false, reason: null, affected: [{ machine_id: 'M02', dependency_impact_index: .8, strongest_path: ['M01', 'M02'], dependency_depth: 1, relationship: 'DIRECT' }] } }] })
  render(<PersistencePanel database={database} />)
  fireEvent.click(await screen.findByText(/ACTIVE · M01 · SIMULATED · session s1/))
  await waitFor(() => expect(getStoredImpact).toHaveBeenCalledWith('e1'))
  expect(await screen.findByText(/M02: 0.800/)).toBeTruthy()
})

it('searches loaded notification history and keeps interrupted distinct from recovery', async () => {
  const interrupted: LiveNotification = { event_id: 'n1', event_type: 'TEMPERATURE_INTERRUPTED', severity: 'WARNING',
    machine_id: 'M01', occurred_at: '2026-12-11T00:00:00Z', session_id: 's1', source: 'SIMULATED',
    message: 'Temperature monitoring interrupted: stale reading', measured_values: { termination_reason: 'stale reading' },
    threshold_c: null, provenance: 'SYNTHETIC_DEMONSTRATION', status: 'INTERRUPTED', related_event_id: 'n0', historical: true }
  vi.mocked(getNotificationHistory).mockResolvedValue({ total: 1, events: [interrupted] })
  render(<PersistencePanel database={database} />)
  expect(await screen.findByText('TEMPERATURE INTERRUPTED')).toBeTruthy()
  expect(screen.getByText('TEMPERATURE INTERRUPTED').closest('tr')?.querySelector('[data-tone="neutral"]')?.textContent).toBe('INTERRUPTED')
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search loaded events' }), { target: { value: 'nonmatching' } })
  expect(screen.queryByText('TEMPERATURE INTERRUPTED')).toBeNull()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search loaded events' }), { target: { value: 'stale reading' } })
  expect(screen.getByText('TEMPERATURE INTERRUPTED')).toBeTruthy()
})
