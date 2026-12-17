// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import ProfileMenu from './ProfileMenu'
import { readPreferences } from '../../services/preferences'
import { changeAdminPassword } from '../../services/api'

vi.mock('../../services/api', () => ({ changeAdminPassword: vi.fn() }))
afterEach(() => { cleanup(); localStorage.clear(); delete document.documentElement.dataset.userId })

it('shows profile data and keeps appearance and navigation preferences per account', () => {
  const navigate = vi.fn(), sidebar = vi.fn()
  render(<ProfileMenu user={{ user_id: 'viewer-a', full_name: 'Demo Viewer', email: 'viewer@example.test', role: 'VIEWER', active: true }} navigate={navigate} onSidebarChange={sidebar} />)
  expect(screen.getByText('VIEWER access')).toBeTruthy()
  expect(screen.getByText('viewer@example.test')).toBeTruthy()
  expect(screen.queryByText('Change password')).toBeNull()
  fireEvent.change(screen.getByLabelText('Appearance'), { target: { value: 'light' } })
  expect(document.documentElement.dataset.theme).toBe('light')
  fireEvent.change(screen.getByLabelText('Preferred landing page'), { target: { value: '/history' } })
  expect(readPreferences('viewer-a').landingPage).toBe('/history')
  expect(readPreferences('viewer-b').appearance).toBe('dark')
  fireEvent.click(screen.getByRole('button', { name: 'Reset preferences' }))
  expect(readPreferences('viewer-a').appearance).toBe('dark')
})

it('requires confirmation before using the existing administrator password API', async () => {
  vi.mocked(changeAdminPassword).mockResolvedValue({})
  render(<ProfileMenu user={{ user_id: 'admin-a', full_name: 'Admin User', username: 'admin', email: '', role: 'ADMIN' }} navigate={() => {}} onSidebarChange={() => {}} />)
  fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'old-password' } })
  fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'new-long-password-123' } })
  fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'mismatch-long-123' } })
  fireEvent.click(screen.getByRole('button', { name: 'Change password and sign out' }))
  expect(screen.getByRole('alert').textContent).toContain('do not match')
  expect(changeAdminPassword).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'new-long-password-123' } })
  fireEvent.click(screen.getByRole('button', { name: 'Change password and sign out' }))
  await waitFor(() => expect(changeAdminPassword).toHaveBeenCalledWith('old-password', 'new-long-password-123'))
})
