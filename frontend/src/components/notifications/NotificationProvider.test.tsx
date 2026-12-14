// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { NotificationProvider } from './NotificationProvider'
import { NotificationBanner, NotificationBell, NotificationSettings, NotificationToasts } from './NotificationUi'
import { getLiveNotifications } from '../../services/api'
import type { LiveNotification } from '../../types/api'

vi.mock('../../services/api', () => ({ API_BASE_URL: 'http://127.0.0.1:8000', getLiveNotifications: vi.fn() }))
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear() })
const warning: LiveNotification = { event_id: 'warning-1', event_type: 'TEMPERATURE_WARNING', severity: 'WARNING', machine_id: 'M01', occurred_at: '2026-12-12T00:00:00Z', session_id: 'test-session', source: 'SIMULATED', message: 'Temperature warning', measured_values: { temperature_c: 33 }, threshold_c: 32, provenance: 'SYNTHETIC_DEMONSTRATION', status: 'ACTIVE', related_event_id: null, historical: false }

it('deduplicates new alerts and keeps the banner after toast dismissal and acknowledgement', async () => {
  vi.stubGlobal('WebSocket', undefined)
  vi.mocked(getLiveNotifications).mockResolvedValueOnce({ events: [], cursor: null }).mockResolvedValue({ events: [warning], cursor: warning.event_id })
  const navigate = vi.fn()
  render(<NotificationProvider sessionId="test-session"><NotificationBell navigate={navigate} /><NotificationBanner navigate={navigate} /><NotificationToasts navigate={navigate} /></NotificationProvider>)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Notifications' })).toBeTruthy())
  await waitFor(() => expect(screen.getByLabelText('Active alerts')).toHaveProperty('textContent', expect.stringContaining('TEMPERATURE WARNING')), { timeout: 4000 })
  expect(screen.getByLabelText('New notifications').querySelectorAll('article')).toHaveLength(1)
  fireEvent.click(screen.getByRole('button', { name: 'Close' }))
  expect(screen.getByLabelText('Active alerts').textContent).toContain('TEMPERATURE WARNING')
  fireEvent.click(screen.getByLabelText('Active alerts').querySelector('button:last-child')!)
  expect(screen.getByLabelText('Active alerts').textContent).toContain('TEMPERATURE WARNING')
})

it('keeps test notices local and handles denied desktop permission', async () => {
  vi.stubGlobal('WebSocket', undefined)
  vi.stubGlobal('Notification', { permission: 'default', requestPermission: vi.fn().mockResolvedValue('denied') })
  vi.mocked(getLiveNotifications).mockResolvedValue({ events: [], cursor: null })
  render(<NotificationProvider sessionId={null}><NotificationSettings /><NotificationToasts navigate={vi.fn()} /></NotificationProvider>)
  fireEvent.click(screen.getByRole('button', { name: 'Enable desktop notifications' }))
  await waitFor(() => expect(screen.getByText('Desktop permission: denied')).toBeTruthy())
  fireEvent.click(screen.getByRole('button', { name: 'Test notification' }))
  expect(screen.getByText(/TEST notification — no sensor event/)).toBeTruthy()
})

it('shows interruption separately from recovery and removes the active banner', async () => {
  vi.stubGlobal('WebSocket', undefined)
  const interrupted: LiveNotification = { ...warning, event_id: 'interrupted-1', event_type: 'TEMPERATURE_INTERRUPTED',
    status: 'INTERRUPTED', severity: 'WARNING', related_event_id: warning.event_id,
    message: 'Temperature warning monitoring interrupted: stale reading' }
  vi.mocked(getLiveNotifications).mockResolvedValue({ events: [warning, interrupted], cursor: interrupted.event_id })
  const navigate = vi.fn()
  render(<NotificationProvider sessionId="test-session"><NotificationBell navigate={navigate} /><NotificationBanner navigate={navigate} /></NotificationProvider>)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Notifications' })).toBeTruthy())
  expect(screen.queryByLabelText('Active alerts')).toBeNull()
  await waitFor(() => expect(screen.getByLabelText('Monitoring interrupted').textContent).toContain('INTERRUPTED'))
  fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
  fireEvent.click(screen.getByRole('button', { name: 'INTERRUPTED' }))
  expect(screen.getByLabelText('Notification centre').textContent).toContain('TEMPERATURE INTERRUPTED')
  expect(screen.getByLabelText('Notification centre').textContent).not.toContain('TEMPERATURE RESOLVED')
})
