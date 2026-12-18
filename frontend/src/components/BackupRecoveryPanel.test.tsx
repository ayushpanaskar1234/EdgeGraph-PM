// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import BackupRecoveryPanel from './BackupRecoveryPanel'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('shows actual backup statistics and confirms deletion before sending it', async () => {
  const backup = { backup_id: '11111111-1111-4111-8111-111111111111', created_at: '2026-12-01T00:00:00Z', backup_type: 'DATABASE',
    backup_size_bytes: 1024, application_version: '0.1.0', schema_version: 6, verification_status: 'VERIFIED',
    counts: { sessions: 1 }, models: [], files: { 'database.sqlite': { size_bytes: 1024, sha256: 'a'.repeat(64) } } }
  const fetchMock = vi.fn(async (url: string, options?: RequestInit) => ({ ok: true, status: 200, json: async () =>
    url.endsWith('/statistics') ? { available: true, schema_version: 6, database_size_bytes: 1048576, wal_size_bytes: 0,
      counts: { sessions: 1, vibration_readings: 2, temperature_readings: 1, feature_windows: 1, inference_results: 0,
        anomaly_events: 0, notifications: 0, impact_snapshots: 0 }, oldest_recording: null, latest_recording: null,
      backup_count: 1, backup_storage_bytes: 1024, last_successful_backup: null, available_disk_bytes: 10485760,
      latest_integrity_check: 'VERIFIED' } : url.endsWith('/operation') ? { state: 'IDLE', progress_percent: 0, backup_id: null, error: null }
      : url.endsWith('/schedule') ? { interval: 'DISABLED', next_run_at: null, last_successful_backup: null, last_error: null }
      : url.includes('/retention-preview') ? { eligible_count: 0, eligible_size_bytes: 0 }
      : url.endsWith('/delete') && options?.method === 'POST' ? { deleted: true } : { backups: [backup] } }))
  vi.stubGlobal('fetch', fetchMock)
  render(<BackupRecoveryPanel />)
  expect(await screen.findByText('1.00 MB')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
  expect(screen.getByRole('alertdialog')).toBeTruthy()
  expect(fetchMock).not.toHaveBeenCalledWith(expect.stringContaining('/delete'), expect.anything())
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('alertdialog')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Create Database Backup' }))
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/backups'),
    expect.objectContaining({ method: 'POST', body: JSON.stringify({ backup_type: 'DATABASE' }) })))
})
