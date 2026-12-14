// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import ReportDownload from './ReportDownload'
import { getStoredSessions } from '../services/api'

vi.mock('../services/api', () => ({ API_BASE_URL: 'http://127.0.0.1:8000', getStoredSessions: vi.fn() }))
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.clearAllMocks() })

it('selects a saved session and downloads the requested CSV once', async () => {
  vi.mocked(getStoredSessions).mockResolvedValue({ limit: 20, offset: 0, total: 1, sessions: [{
    session_id: 's1', machine_id: 'M01', source: 'SIMULATED', status: 'STOPPED',
    started_at: '2026-12-01T00:00:00Z', ended_at: '2026-12-01T00:01:00Z', initial_scenario: 'NORMAL', termination_reason: null }] })
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  const fetcher = vi.fn().mockResolvedValue({ ok: true, blob: async () => new Blob(['session_id\r\ns1\r\n']) })
  vi.stubGlobal('fetch', fetcher)
  vi.stubGlobal('URL', { ...URL, createObjectURL: vi.fn(() => 'blob:test'), revokeObjectURL: vi.fn() })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  render(<ReportDownload kind="readings" />)
  fireEvent.click(screen.getByRole('button', { name: 'Export Sensor Data CSV' }))
  await waitFor(() => expect(getStoredSessions).toHaveBeenCalled())
  fireEvent.change(screen.getByLabelText('Saved session'), { target: { value: 's1' } })
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Export Sensor Data CSV' }))
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(1))
  expect(fetcher.mock.calls[0][0]).toContain('/api/reports/s1/readings.csv')
})

it('shows a backend report error without starting a second download', async () => {
  vi.mocked(getStoredSessions).mockResolvedValue({ limit: 20, offset: 0, total: 1, sessions: [{
    session_id: 's1', machine_id: 'M01', source: 'SIMULATED', status: 'STOPPED',
    started_at: '2026-12-01T00:00:00Z', ended_at: '2026-12-01T00:01:00Z', initial_scenario: 'NORMAL', termination_reason: null }] })
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  let finish!: (value: unknown) => void
  const fetcher = vi.fn(() => new Promise(resolve => { finish = resolve }))
  vi.stubGlobal('fetch', fetcher)
  render(<ReportDownload report />)
  fireEvent.click(screen.getByRole('button', { name: 'Generate Condition Report' }))
  await waitFor(() => expect(getStoredSessions).toHaveBeenCalled())
  fireEvent.change(screen.getByLabelText('Saved session'), { target: { value: 's1' } })
  const button = within(screen.getByRole('dialog')).getByRole('button', { name: 'Download PDF report' })
  fireEvent.click(button)
  expect((button as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(button)
  expect(fetcher).toHaveBeenCalledTimes(1)
  finish({ ok: false, status: 404, json: async () => ({ detail: 'No saved data in selected range' }) })
  expect((await screen.findByRole('alert')).textContent).toContain('No saved data')
})
