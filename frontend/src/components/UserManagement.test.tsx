// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import UserManagement from './UserManagement'

const viewer = { user_id: 'viewer-1', full_name: 'Demo Viewer', email: 'viewer@example.test', username: null,
  role: 'VIEWER', active: true, created_at: '2026-12-01T10:00:00Z', last_login_at: null }

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('keeps sensitive account actions behind a keyboard-accessible confirmation dialog', async () => {
  const fetchMock = vi.fn(async (url: string, options?: RequestInit) => ({ ok: true, json: async () =>
    url.endsWith('/users') && (!options || options.method === 'GET') ? { users: [viewer] } : url.includes('/audit') ? { events: [] } : {} }))
  vi.stubGlobal('fetch', fetchMock)
  render(<UserManagement />)
  const actions = await screen.findByRole('button', { name: 'Actions for Demo Viewer' })
  fireEvent.click(actions)
  expect(screen.getByRole('menu')).toBeTruthy()
  fireEvent.click(screen.getByRole('menuitem', { name: 'Deactivate account' }))
  const dialog = screen.getByRole('alertdialog')
  expect(dialog).toBeTruthy()
  expect(fetchMock).toHaveBeenCalledTimes(2)
  fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Cancel' }))
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('alertdialog')).toBeNull()
  expect(document.activeElement).toBe(actions)
  fireEvent.click(actions)
  fireEvent.click(screen.getByRole('menuitem', { name: 'Deactivate account' }))
  fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('users/viewer-1'), expect.objectContaining({ method: 'PATCH', body: JSON.stringify({ active: false }) })))
})

it('shows administrator retention preview and confirms sign out of all sessions', async () => {
  const fetchMock = vi.fn(async (url: string) => ({ ok: true, json: async () =>
    url.endsWith('/users') ? { users: [viewer] } : url.includes('retention-preview')
      ? { retention_days: 180, cutoff: '2026-01-01T00:00:00Z', eligible_count: 2, deletion_performed: false }
      : { events: [] } }))
  vi.stubGlobal('fetch', fetchMock)
  render(<UserManagement mode="audit" />)
  expect(await screen.findByText(/2 records older than/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Sign out all my sessions' }))
  expect(screen.getByRole('alertdialog')).toBeTruthy()
  expect(fetchMock).not.toHaveBeenCalledWith(expect.stringContaining('logout-all'), expect.anything())
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('alertdialog')).toBeNull()
})
