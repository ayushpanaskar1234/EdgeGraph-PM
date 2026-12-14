// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import HardwareConnectionPanel from './HardwareConnectionPanel'
import { connectHardware, disconnectHardware, getHardwarePorts } from '../services/api'
import type { HardwareStatus } from '../types/api'

vi.mock('../services/api', () => ({ getHardwarePorts: vi.fn(), connectHardware: vi.fn(), disconnectHardware: vi.fn() }))
const disconnected: HardwareStatus = {
  implemented: true, connection_state: 'DISCONNECTED', port: null, baud_rate: null,
  device_identified: false, firmware_version: null, boot_id: null,
  adxl345_initialized: null, temperature_sensor_type: null, temperature_sensor_initialized: null,
  ds18b20_initialized: null, vibration_target_hz: null, temperature_target_hz: null, session_id: null,
  vibration_freshness: 'NO_DATA', temperature_freshness: 'NO_DATA',
  latest_vibration_at: null, latest_temperature_at: null,
  accepted_messages: 0, rejected_messages: 0, protocol_rejection_counts: {},
  accepted_readings: 0, rejected_readings: 0, pre_identification_rejections: 0, startup_sync_discards: 0, startup_boot_messages: 0,
  protocol_error: null, error: null,
}
afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('hardware connection controls', () => {
  it('keeps connect disabled when no serial port is discovered', async () => {
    vi.mocked(getHardwarePorts).mockResolvedValue({ ports: [] })
    render(<HardwareConnectionPanel hardware={disconnected} online simulationRunning={false} onChanged={vi.fn()} />)
    expect(await screen.findByText('No ports detected')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Connect hardware' }) as HTMLButtonElement).disabled).toBe(true)
    expect(connectHardware).not.toHaveBeenCalled()
  })

  it('connects only to a discovered port and blocks simulation overlap', async () => {
    vi.mocked(getHardwarePorts).mockResolvedValue({ ports: [{ port: 'COM7', description: 'USB Serial', manufacturer: null, vid: null, pid: null }] })
    vi.mocked(connectHardware).mockResolvedValue({ ...disconnected, connection_state: 'WAITING_FOR_DEVICE', port: 'COM7', baud_rate: 115200 })
    const changed = vi.fn().mockResolvedValue(undefined)
    const view = render(<HardwareConnectionPanel hardware={disconnected} online simulationRunning onChanged={changed} />)
    await screen.findByText('COM7 · USB Serial')
    const connect = screen.getByRole('button', { name: 'Connect hardware' }) as HTMLButtonElement
    expect(connect.disabled).toBe(true)
    view.rerender(<HardwareConnectionPanel hardware={disconnected} online simulationRunning={false} onChanged={changed} />)
    fireEvent.click(connect)
    await waitFor(() => expect(connectHardware).toHaveBeenCalledWith('COM7', 115200))
    await waitFor(() => expect(changed).toHaveBeenCalledTimes(1))
  })

  it('disconnects a selected hardware session', async () => {
    vi.mocked(getHardwarePorts).mockResolvedValue({ ports: [] })
    vi.mocked(disconnectHardware).mockResolvedValue(disconnected)
    render(<HardwareConnectionPanel hardware={{ ...disconnected, connection_state: 'RECEIVING_DATA', port: 'COM7', session_id: 's1' }} online simulationRunning={false} onChanged={vi.fn().mockResolvedValue(undefined)} />)
    fireEvent.click(screen.getByRole('button', { name: 'Disconnect hardware' }))
    await waitFor(() => expect(disconnectHardware).toHaveBeenCalledTimes(1))
  })

  it('shows a connection error and blocks a second pending request', async () => {
    vi.mocked(getHardwarePorts).mockResolvedValue({ ports: [{ port: 'COM7', description: null, manufacturer: null, vid: null, pid: null }] })
    let fail!: (reason: Error) => void
    vi.mocked(connectHardware).mockImplementation(() => new Promise((_resolve, reject) => { fail = reject }))
    render(<HardwareConnectionPanel hardware={disconnected} online simulationRunning={false} onChanged={vi.fn().mockResolvedValue(undefined)} />)
    await screen.findByText('COM7 · Unknown device')
    const connect = screen.getByRole('button', { name: 'Connect hardware' }) as HTMLButtonElement
    fireEvent.click(connect)
    expect(connect.disabled).toBe(true)
    fireEvent.click(connect)
    expect(connectHardware).toHaveBeenCalledTimes(1)
    fail(new Error('Selected port is busy'))
    expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Selected port is busy')
  })

  it('shows the active thermistor and synchronizes the selected baud', async () => {
    vi.mocked(getHardwarePorts).mockResolvedValue({ ports: [{ port: 'COM3', description: 'CP210x', manufacturer: null, vid: null, pid: null }] })
    render(<HardwareConnectionPanel hardware={{ ...disconnected, connection_state: 'RECEIVING_DATA',
      port: 'COM3', baud_rate: 115200, device_identified: true, temperature_sensor_type: 'NTC_THERMISTOR',
      temperature_sensor_initialized: true, vibration_target_hz: 50, temperature_target_hz: 1 }}
      online simulationRunning={false} onChanged={vi.fn()} />)
    expect(await screen.findByText('NTC_THERMISTOR initialized')).toBeTruthy()
    expect((screen.getByRole('combobox', { name: 'Baud rate' }) as HTMLSelectElement).value).toBe('115200')
    expect(screen.queryByText('DS18B20 initialized')).toBeNull()
    expect(screen.getByText('50 / 1 Hz')).toBeTruthy()
  })

  it('reflects an already active non-default baud instead of the new-connection default', async () => {
    vi.mocked(getHardwarePorts).mockResolvedValue({ ports: [{ port: 'COM7', description: null, manufacturer: null, vid: null, pid: null }] })
    render(<HardwareConnectionPanel hardware={{ ...disconnected, connection_state: 'RECEIVING_DATA',
      port: 'COM7', baud_rate: 230400, device_identified: true, temperature_sensor_type: 'DS18B20',
      temperature_sensor_initialized: true, ds18b20_initialized: true }}
      online simulationRunning={false} onChanged={vi.fn()} />)
    expect(await screen.findByText('DS18B20 initialized')).toBeTruthy()
    expect((screen.getByRole('combobox', { name: 'Baud rate' }) as HTMLSelectElement).value).toBe('230400')
  })
})
