// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import PhysicalLiveControls from './PhysicalLiveControls'
import type { HardwareStatus, ModelSelection } from '../types/api'

const verify = vi.hoisted(() => vi.fn())
vi.mock('../services/api', () => ({ verifyPhysicalHardware: verify, setPhysicalExperimentalMode: vi.fn() }))
afterEach(() => { cleanup(); verify.mockReset() })

const selection = { source: 'LIVE_HARDWARE', experimental_physical_model: { available: true, live_inference_enabled: false, hardware_verification_status: 'UNVERIFIED' } } as ModelSelection
const hardware = { connection_state: 'CONNECTED', device_identified: true, session_id: 'test-session' } as unknown as HardwareStatus

it('blocks saving without an identified current physical session', () => {
  render(<PhysicalLiveControls selection={selection} hardware={null} />)
  fireEvent.click(screen.getByRole('button', { name: 'Enter verified setup checks' }))
  expect((screen.getByRole('button', { name: 'Save verified checks for this session' }) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/Connect and identify an active physical device/)).toBeTruthy()
})

it('lists missing and too-short fields before sending any verification', () => {
  render(<PhysicalLiveControls selection={selection} hardware={hardware} />)
  fireEvent.click(screen.getByRole('button', { name: 'Enter verified setup checks' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save verified checks for this session' }))
  expect(screen.getByRole('alert').textContent).toContain('Maximum current evidence (at least 8 characters)')
  expect(verify).not.toHaveBeenCalled()
})
