import { useEffect, useState } from 'react'
import { connectHardware, disconnectHardware, getHardwarePorts } from '../services/api'
import type { HardwareStatus, SerialPortInfo } from '../types/api'

export default function HardwareConnectionPanel({ hardware, online, simulationRunning, onChanged }: {
  hardware: HardwareStatus | null; online: boolean; simulationRunning: boolean; onChanged: () => Promise<void>
}) {
  const [ports, setPorts] = useState<SerialPortInfo[]>([])
  const [port, setPort] = useState('')
  const [baud, setBaud] = useState(115200)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const connected = hardware?.connection_state !== 'DISCONNECTED' && hardware?.connection_state != null
  const refreshPorts = async () => {
    setError(null)
    try {
      const result = await getHardwarePorts()
      setPorts(result.ports)
      setPort(current => connected && hardware?.port ? hardware.port : result.ports.some(item => item.port === current) ? current : result.ports[0]?.port ?? '')
    } catch (reason) {
      setPorts([])
      setPort('')
      setError(reason instanceof Error ? reason.message : 'Port discovery failed.')
    }
  }
  useEffect(() => { if (online) void refreshPorts() }, [online])
  useEffect(() => {
    if (connected) {
      if (hardware?.port) setPort(hardware.port)
      if (hardware?.baud_rate) setBaud(hardware.baud_rate)
    }
  }, [connected, hardware?.port, hardware?.baud_rate])

  const act = async (operation: () => Promise<HardwareStatus>) => {
    setBusy(true)
    setError(null)
    try { await operation(); await onChanged() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Hardware operation failed.'); await onChanged() }
    finally { setBusy(false) }
  }
  return <section className="panel" aria-label="Hardware connection">
    <h2>USB serial hardware</h2>
    <p className="mt-2 text-xs text-slate-400">Software connection controls only. A detected port is not proof of an ESP32 or working sensors. Physical wiring and calibration are pending.</p>
    <div className="mt-4 flex flex-wrap items-end gap-3">
      <label className="text-sm">Detected port <select aria-label="Detected serial port" value={port} disabled={!online || busy || connected} onChange={event => setPort(event.target.value)}><option value="">{ports.length ? 'Select port' : 'No ports detected'}</option>{connected && hardware?.port && !ports.some(item => item.port === hardware.port) && <option value={hardware.port}>{hardware.port} · Active connection</option>}{ports.map(item => <option key={item.port} value={item.port}>{item.port} · {item.description ?? 'Unknown device'}</option>)}</select></label>
      <label className="text-sm">Baud rate <select aria-label="Baud rate" value={baud} disabled={!online || busy || connected} onChange={event => setBaud(Number(event.target.value))}>{[115200, 230400, 460800].map(rate => <option key={rate} value={rate}>{rate}</option>)}</select></label>
      <button type="button" disabled={!online || busy} onClick={() => void refreshPorts()} className="border border-slate-500 text-slate-100">Refresh ports</button>
      <button type="button" disabled={!online || busy || simulationRunning || connected || !port} onClick={() => void act(() => connectHardware(port, baud))} className="bg-sky-400 text-slate-950">Connect hardware</button>
      <button type="button" disabled={!online || busy || !connected} onClick={() => void act(disconnectHardware)} className="border border-slate-500 text-slate-100">Disconnect hardware</button>
    </div>
    <dl className="mt-4 grid grid-cols-2 gap-2 text-sm"><dt>Connection</dt><dd>{hardware?.connection_state ?? 'Unavailable'}</dd><dt>Port / baud</dt><dd>{hardware?.port ?? 'None'} / {hardware?.baud_rate ?? '—'}</dd><dt>Device identified</dt><dd>{hardware?.device_identified ? 'YES' : 'NO'}</dd><dt>Firmware</dt><dd>{hardware?.firmware_version ?? 'Unavailable'}</dd><dt>ADXL345 initialized</dt><dd>{hardware?.adxl345_initialized == null ? 'Unknown' : hardware.adxl345_initialized ? 'YES' : 'NO'}</dd><dt>{hardware?.temperature_sensor_type ?? 'Temperature sensor'} initialized</dt><dd>{hardware?.temperature_sensor_initialized == null ? 'Unknown' : hardware.temperature_sensor_initialized ? 'YES' : 'NO'}</dd><dt>Firmware vibration / temperature targets</dt><dd>{hardware?.vibration_target_hz != null && hardware?.temperature_target_hz != null ? `${hardware.vibration_target_hz} / ${hardware.temperature_target_hz} Hz` : 'Unavailable'}</dd><dt>Vibration / temperature</dt><dd>{hardware?.vibration_freshness ?? 'NO_DATA'} / {hardware?.temperature_freshness ?? 'NO_DATA'}</dd><dt>Accepted / rejected readings</dt><dd>{hardware ? `${hardware.accepted_readings} / ${hardware.rejected_readings}` : 'Unavailable'}</dd><dt>Before identification</dt><dd>{hardware?.pre_identification_rejections ?? 'Unavailable'}</dd><dt>Startup sync discards</dt><dd>{hardware?.startup_sync_discards ?? 'Unavailable'}</dd><dt>ESP32 boot messages</dt><dd>{hardware?.startup_boot_messages ?? 'Unavailable'}</dd><dt>Protocol rejected</dt><dd>{hardware?.rejected_messages ?? 'Unavailable'}</dd><dt>Protocol reasons</dt><dd>{hardware ? Object.entries(hardware.protocol_rejection_counts).map(([reason, count]) => `${reason}: ${count}`).join(', ') || 'None' : 'Unavailable'}</dd></dl>
    {hardware?.protocol_error && <p className="mt-2 text-xs text-amber-200">Last protocol rejection: {hardware.protocol_error}</p>}
    {(error || hardware?.error) && <p role="alert" className="mt-3 text-sm text-amber-200">{error ?? hardware?.error}</p>}
  </section>
}
