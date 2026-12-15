// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import AuthApp from './AuthApp'

vi.mock('./pages/Dashboard', () => ({ default: ({ authUser }: { authUser: { full_name: string } }) => <p>Dashboard for {authUser.full_name}</p> }))
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

it('requests a code, accepts pasted digits and enters the protected dashboard', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Authentication required' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ challenge_id: 'challenge-1' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ user: { user_id: 'u1', full_name: 'Test Admin', email: 'admin@example.com', role: 'ADMIN' } }) })
  vi.stubGlobal('fetch', fetcher)
  render(<AuthApp />)
  await screen.findByLabelText('Email address')
  fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'admin@example.com' } })
  fireEvent.click(screen.getByRole('button', { name: 'Send verification code' }))
  await screen.findByLabelText('Six-digit code')
  fireEvent.change(screen.getByLabelText('Six-digit code'), { target: { value: '123456' } })
  fireEvent.click(screen.getByRole('button', { name: 'Verify and Sign In' }))
  await waitFor(() => expect(screen.getByText('Dashboard for Test Admin')).toBeTruthy())
  expect(fetcher.mock.calls[1][1].credentials).toBe('include')
})

it('signs in an administrator through the password tab without requesting an OTP', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Authentication required' }) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ user: { user_id: 'a1', full_name: 'Owner', username: 'owner', email: null, role: 'ADMIN' } }) })
  vi.stubGlobal('fetch', fetcher)
  render(<AuthApp />)
  await screen.findByRole('tab', { name: 'ADMIN LOGIN' })
  fireEvent.click(screen.getByRole('tab', { name: 'ADMIN LOGIN' }))
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'owner' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'A long owner passphrase 2026' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))
  await waitFor(() => expect(screen.getByText('Dashboard for Owner')).toBeTruthy())
  expect(fetcher.mock.calls[1][0]).toContain('/api/auth/admin/login')
})
