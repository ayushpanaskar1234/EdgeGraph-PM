import { useState } from 'react'
import { setPhysicalExperimentalMode, verifyPhysicalHardware } from '../services/api'
import type { HardwareVerificationInput } from '../services/api'
import type { HardwareStatus, ModelSelection } from '../types/api'

const numberFields = [
  ['motor_rated_min_v', 'Verified motor minimum voltage (V)'],
  ['motor_rated_max_v', 'Verified motor maximum voltage (V)'],
  ['measured_supply_v', 'Measured supply voltage during operation (V)'],
  ['motor_max_current_a', 'Documented motor maximum current (A)'],
] as const
const batteryChecks = [
  ['battery_holder_checked', 'Battery holder is suitable and checked'],
  ['battery_wiring_checked', 'Battery wiring is suitable and checked'],
  ['battery_current_compatible', 'Battery and wiring current capacity is compatible with motor maximum current'],
  ['electrical_protection_checked', 'Appropriate electrical protection is installed and checked'],
] as const
const checks = [
  ['motor_securely_fixed', 'Motor securely fixed to a repeatable mount'],
  ['sensor_mounting_checked', 'Sensors securely mounted on the casing'],
  ['wiring_insulated', 'Motor and sensor wiring checked and insulated'],
  ['supply_independent_of_esp32_usb', 'Motor supply independent of ESP32 and laptop USB'],
  ['user_confirms_checks', 'I personally verified these values and checks'],
] as const

export default function PhysicalLiveControls({ selection, hardware, onChanged }: { selection: ModelSelection | null; hardware?: HardwareStatus | null; onChanged?: () => Promise<void> }) {
  const physical = selection?.experimental_physical_model
  const activeSession = hardware?.device_identified === true && hardware.session_id != null && hardware.connection_state !== 'DISCONNECTED' && selection?.source === 'LIVE_HARDWARE'
  const [values, setValues] = useState<Record<string, string>>({})
  const [checked, setChecked] = useState<Record<string, boolean>>({})
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [showChecks, setShowChecks] = useState(false)
  const [connectionType, setConnectionType] = useState('')
  const [errors, setErrors] = useState<string[]>([])
  const inputClass = 'rounded border border-slate-500 bg-slate-900 px-2 py-1 text-slate-100 placeholder:text-slate-400 focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400'
  const refresh = async () => { await onChanged?.() }
  const submit = async () => {
    if (!activeSession) { setErrors(['Connect and identify an active physical device first']); return }
    const body = Object.fromEntries(numberFields.map(([key]) => [key, Number(values[key])])) as Record<string, number>
    const missing = [...numberFields.filter(([key]) => !values[key]).map(([, label]) => label),
      ...(!connectionType ? ['Power connection type'] : []),
      ...((values.current_evidence ?? '').trim().length < 8 ? ['Maximum current evidence (at least 8 characters)'] : []),
      ...((values.measured_supply_instrument ?? '').trim().length < 3 ? ['Supply measurement instrument (at least 3 characters)'] : []),
      ...checks.filter(([key]) => !checked[key]).map(([, label]) => label),
      ...(connectionType === 'DIRECT_BATTERY' ? [
        ...batteryChecks.filter(([key]) => !checked[key]).map(([, label]) => label),
        ...((values.electrical_protection_description ?? '').trim().length < 8 ? ['Electrical protection description (at least 8 characters)'] : []),
      ] : !values.switch_or_driver_rating_a ? ['Switch or driver current rating'] : [])]
    if (missing.length) { setErrors(missing); return }
    setErrors([])
    const payload = { ...body, power_connection_type: connectionType,
      ...(connectionType === 'DIRECT_BATTERY' ? { ...Object.fromEntries(batteryChecks.map(([key]) => [key, checked[key]])), electrical_protection_description: values.electrical_protection_description } : { switch_or_driver_rating_a: Number(values.switch_or_driver_rating_a) }),
      current_evidence: values.current_evidence ?? '', measured_supply_instrument: values.measured_supply_instrument ?? '', ...Object.fromEntries(checks.map(([key]) => [key, checked[key]])) } as HardwareVerificationInput
    setBusy(true); setMessage(null)
    try { await verifyPhysicalHardware(payload); setMessage('Checks saved for this device session. Experimental mode remains disabled.'); await refresh() }
    catch (error) { setMessage(error instanceof Error ? error.message : 'Verification failed') }
    finally { setBusy(false) }
  }
  const toggle = async () => {
    setBusy(true); setMessage(null)
    try { await setPhysicalExperimentalMode(!physical?.live_inference_enabled); await refresh() }
    catch (error) { setMessage(error instanceof Error ? error.message : 'Mode change failed') }
    finally { setBusy(false) }
  }
  return <div className="mt-3 text-sm" aria-label="Experimental live controls">
    <p>Hardware checks: {physical?.hardware_verification_status ?? 'UNVERIFIED'} · live mode: {physical?.live_inference_enabled ? 'ENABLED' : 'DISABLED'}</p>
    <p className="mt-1 text-amber-200" id="physical-live-blocker">{physical?.live_inference_reason ?? 'Physical model status unavailable'}</p>
    <div className="mt-2 flex flex-wrap gap-2">
      <button type="button" onClick={() => setShowChecks(!showChecks)} disabled={busy} className="border border-slate-500 px-2 py-1">{showChecks ? 'Hide setup checks' : 'Enter verified setup checks'}</button>
      <button type="button" onClick={() => void toggle()} disabled={busy || !physical?.available || (!physical.live_inference_enabled && physical.hardware_verification_status !== 'USER_CONFIRMED')} aria-describedby="physical-live-blocker" className="border border-slate-500 px-2 py-1">{physical?.live_inference_enabled ? 'Disable' : 'Enable'} experimental live mode</button>
    </div>
    {showChecks && <div className="mt-3 grid gap-2 rounded border border-slate-600 p-3">
      <p className="text-xs text-amber-200">Enter actual documented or measured values only. Handheld recordings do not satisfy fixed mounting. Checks are scoped to the connected device session.</p>
      <label className="grid gap-1">Power connection type<select value={connectionType} onChange={event => setConnectionType(event.target.value)} className={inputClass}><option value="">Select the actual connection</option><option value="DIRECT_BATTERY">Direct battery connection</option><option value="RATED_SWITCH">Rated switch</option><option value="MOTOR_DRIVER">Motor driver</option></select></label>
      {numberFields.map(([key, label]) => <label key={key} className="grid gap-1">{label}<input type="number" min="0" step="any" placeholder="Enter verified value" value={values[key] ?? ''} onChange={event => setValues({ ...values, [key]: event.target.value })} className={inputClass} /></label>)}
      {connectionType && connectionType !== 'DIRECT_BATTERY' && <label className="grid gap-1">Switch or driver current rating (A)<input type="number" min="0" step="any" placeholder="Enter rated current" value={values.switch_or_driver_rating_a ?? ''} onChange={event => setValues({ ...values, switch_or_driver_rating_a: event.target.value })} className={inputClass} /></label>}
      {connectionType === 'DIRECT_BATTERY' && <><p className="text-xs text-amber-200">Verify the battery holder, wiring, current capacity and installed electrical protection.</p>{batteryChecks.map(([key, label]) => <label key={key} className="flex gap-2"><input type="checkbox" checked={checked[key] ?? false} onChange={event => setChecked({ ...checked, [key]: event.target.checked })} />{label}</label>)}<label className="grid gap-1">Electrical protection description<input placeholder="Describe the actual protection" value={values.electrical_protection_description ?? ''} onChange={event => setValues({ ...values, electrical_protection_description: event.target.value })} className={inputClass} /></label></>}
      <label className="grid gap-1">Evidence for maximum current (motor datasheet or measured stall current)<input placeholder="State the verified source" value={values.current_evidence ?? ''} onChange={event => setValues({ ...values, current_evidence: event.target.value })} className={inputClass} /></label>
      <label className="grid gap-1">Supply measurement instrument<input placeholder="Name the instrument used" value={values.measured_supply_instrument ?? ''} onChange={event => setValues({ ...values, measured_supply_instrument: event.target.value })} className={inputClass} /></label>
      {checks.map(([key, label]) => <label key={key} className="flex gap-2"><input type="checkbox" checked={checked[key] ?? false} onChange={event => setChecked({ ...checked, [key]: event.target.checked })} />{label}</label>)}
      <button type="button" onClick={() => void submit()} disabled={busy || !activeSession} className="border border-slate-500 px-2 py-1">Save verified checks for this session</button>
      {!activeSession && <p className="text-amber-200">Connect and identify an active physical device before saving checks.</p>}
      {errors.length > 0 && <p role="alert" className="text-rose-300">Complete these required checks: {errors.join('; ')}</p>}
    </div>}
    {message && <p role="alert" className="mt-2 text-amber-200">{message}</p>}
  </div>
}
