import { useEffect, useState } from 'react'
import { annotatePhysicalState, confirmPhysicalCandidate, getPhysicalCollection, type PhysicalCollection } from '../services/api'

const states = ['UNKNOWN', 'MOTOR_OFF', 'STARTUP', 'STEADY_RUNNING', 'SHUTDOWN', 'MANUAL_TEST'] as const

export default function PhysicalDatasetPanel({ sessionId, connected, visible = true }: { sessionId: string | null; connected: boolean; visible?: boolean }) {
  const [collection, setCollection] = useState<PhysicalCollection | null>(null)
  const [sessionLookup, setSessionLookup] = useState('')
  const [reviewSessionId, setReviewSessionId] = useState('')
  const [state, setState] = useState<string>('UNKNOWN')
  const [confirmation, setConfirmation] = useState('')
  const [mounting, setMounting] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const selectedSessionId = reviewSessionId || sessionId || undefined
  const refresh = async () => {
    try { setCollection(await getPhysicalCollection(selectedSessionId)) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Collection status unavailable') }
  }
  useEffect(() => {
    if (!visible) return
    void refresh()
    const timer = window.setInterval(() => { void refresh() }, 2000)
    return () => window.clearInterval(timer)
  }, [selectedSessionId, visible])
  const active = connected && collection?.saved_session && collection.session_id === sessionId && ['RECEIVING_DATA', 'DEGRADED', 'STALE'].includes(collection.connection_state)
  const annotationDisabledReason = !connected ? 'Backend unavailable.'
    : !collection?.saved_session ? 'Load a saved physical session first.'
    : !active ? 'New annotations require this session to be connected and identified.'
    : busy ? 'Saving; please wait.' : null
  const confirmationDisabledReason = !connected ? 'Backend unavailable.'
    : !collection?.saved_session ? 'Load a saved physical session first.'
    : !collection.has_metadata ? 'Saved physical device metadata is required.'
    : !collection.annotations.some(item => item.state === 'STEADY_RUNNING') ? 'A saved STEADY_RUNNING annotation is required.'
    : confirmation.trim().length < 10 ? 'Describe the observed normal conditions (at least 10 characters).'
    : mounting.trim().length < 10 ? 'Describe the actual sensor mounting (at least 10 characters).'
    : busy ? 'Saving; please wait.' : null
  const submitState = async () => {
    if (!collection?.session_id) return
    setBusy(true); setError('')
    try { await annotatePhysicalState(collection.session_id, state); await refresh() }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Annotation failed') }
    finally { setBusy(false) }
  }
  const confirm = async () => {
    if (!collection?.session_id) return
    setBusy(true); setError('')
    try { await confirmPhysicalCandidate(collection.session_id, confirmation, mounting); await refresh() }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Confirmation failed') }
    finally { setBusy(false) }
  }
  return <section className="panel" aria-label="Physical dataset collection">
    <h2>Physical dataset collection · LIVE_HARDWARE</h2>
    <p className="mt-2 text-sm text-slate-400">Labels record your observation. These controls do not start or stop the motor. Disconnecting hardware keeps saved data. Candidate confirmation can be recorded after shutdown or disconnection; calibration is still required for training export.</p>
    <div className="mt-4 flex flex-wrap items-end gap-3"><label className="text-sm">Review saved physical session ID<input className="mt-1 block w-full rounded bg-slate-900 p-2" value={sessionLookup} onChange={event => setSessionLookup(event.target.value)} placeholder="Paste a saved session ID" /></label><button className="rounded bg-slate-700 px-3 py-2 text-sm" onClick={() => { setCollection(null); setReviewSessionId(sessionLookup.trim()) }}>Load session</button></div>
    <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
      <div><dt>Session ID</dt><dd className="break-all">{collection?.session_id ?? 'None'}</dd></div>
      <div><dt>Connection</dt><dd>{collection?.connection_state ?? 'Unavailable'}</dd></div>
      <div><dt>Operating state</dt><dd>{collection?.current_state ?? 'UNKNOWN'}</dd></div>
      <div><dt>Duration</dt><dd>{collection ? `${collection.duration_seconds} s` : 'Unavailable'}</dd></div>
      <div><dt>Vibration / temperature</dt><dd>{collection ? `${collection.vibration_count} / ${collection.temperature_count}` : 'Unavailable'}</dd></div>
      <div><dt>READY / invalid features</dt><dd>{collection ? `${collection.ready_features} / ${collection.invalid_features}` : 'Unavailable'}</dd></div>
      <div><dt>Eligible training windows</dt><dd>{collection?.eligible_training_windows ?? 'Unavailable'}</dd></div>
      <div><dt>Effective sampling rate</dt><dd>{collection?.effective_rate_hz?.toFixed(2) ?? 'Unavailable'} Hz</dd></div>
      <div><dt>Temperature calibration</dt><dd>{collection?.calibration_status ?? 'UNCALIBRATED'}</dd></div>
      <div><dt>Candidate normal recording</dt><dd>{collection?.candidate_normal ? 'Confirmed' : 'Not confirmed'}</dd></div>
      <div><dt>Reference comparisons</dt><dd>{collection?.reference_count ?? 'Unavailable'}</dd></div>
      <div><dt>Collection progress</dt><dd>{collection?.progress ?? 'Unavailable'}</dd></div>
    </dl>
    <div className="mt-4 flex flex-wrap items-end gap-3"><label className="text-sm">Observed operating state<select aria-label="Observed operating state" className="mt-1 block rounded bg-slate-900 p-2" value={state} onChange={event => setState(event.target.value)}>{states.map(item => <option key={item}>{item}</option>)}</select></label><button className="rounded bg-sky-700 px-3 py-2 text-sm disabled:opacity-50" disabled={!!annotationDisabledReason} aria-describedby="physical-annotation-reason" onClick={submitState}>Save state annotation</button></div>
    <p id="physical-annotation-reason" className="mt-1 text-xs text-slate-400">{annotationDisabledReason ?? 'Ready to save an observed state boundary.'}</p>
    <div className="mt-4 grid gap-2 sm:grid-cols-2"><label className="text-sm">Normal operating conditions confirmed by you<input className="mt-1 block w-full rounded bg-slate-900 p-2" value={confirmation} onChange={event => setConfirmation(event.target.value)} placeholder="Describe observed normal operation" /></label><label className="text-sm">Sensor mounting and configuration<input className="mt-1 block w-full rounded bg-slate-900 p-2" value={mounting} onChange={event => setMounting(event.target.value)} placeholder="Describe actual motor casing mounting" /></label></div>
    <button className="mt-3 rounded bg-sky-700 px-3 py-2 text-sm disabled:opacity-50" disabled={!!confirmationDisabledReason} aria-describedby="physical-candidate-reason" onClick={confirm}>Confirm candidate normal session</button>
    <p id="physical-candidate-reason" className="mt-1 text-xs text-slate-400">{confirmationDisabledReason ?? 'Ready to confirm this candidate; training eligibility remains separate.'}</p>
    {collection?.annotations.length ? <div className="mt-4"><h3 className="text-sm font-semibold">Saved operating-state timeline</h3><p className="text-xs text-slate-400">Markers use recorded source timestamps; they do not change annotations.</p><div className="overflow-x-auto"><div className="annotation-timeline" role="img" aria-label={`Saved annotations: ${collection.annotations.map(item => `${item.state} at ${item.effective_ts_ms} milliseconds`).join(', ')}`}>{collection.annotations.map((item, index) => <div key={`${item.effective_ts_ms}-${index}`} className="annotation-marker" style={{ left: `${Math.min(97, Math.max(3, item.effective_ts_ms / Math.max(1, collection.duration_seconds * 1000, collection.annotations.at(-1)?.effective_ts_ms ?? 1) * 94 + 3))}%` }}><span>{item.state.replaceAll('_', ' ')}</span><small>{(item.effective_ts_ms / 1000).toFixed(1)}s</small></div>)}</div></div></div> : null}
    {error && <p role="alert" className="mt-3 text-sm text-amber-200">{error}</p>}
  </section>
}
