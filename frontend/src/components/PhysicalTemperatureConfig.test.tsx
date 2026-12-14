// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PhysicalTemperatureConfig from './PhysicalTemperatureConfig'

const getConfig = vi.hoisted(() => vi.fn())
const setConfig = vi.hoisted(() => vi.fn())
vi.mock('../services/api', () => ({ getPhysicalTemperatureConfig: getConfig, setPhysicalTemperatureConfig: setConfig }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('rejects inverted thresholds and submits explicit 32/30 demonstration settings', async () => {
  getConfig.mockResolvedValue({ enabled: false, warning_threshold_c: null, clear_threshold_c: null })
  setConfig.mockResolvedValue({ enabled: false })
  render(<PhysicalTemperatureConfig onChanged={async () => {}} />)
  fireEvent.change(screen.getByLabelText('Warning temperature (°C)'), { target: { value: '30' } })
  fireEvent.change(screen.getByLabelText('Warning clearance temperature (°C)'), { target: { value: '32' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save thermal settings' }))
  expect(screen.getByRole('alert').textContent).toContain('clearance must be lower')
  expect(setConfig).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('Warning temperature (°C)'), { target: { value: '32' } })
  fireEvent.change(screen.getByLabelText('Warning clearance temperature (°C)'), { target: { value: '30' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save thermal settings' }))
  await waitFor(() => expect(setConfig).toHaveBeenCalledWith(32, 30, false))
})
