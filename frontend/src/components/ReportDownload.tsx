import { useEffect, useRef, useState } from 'react'
import { API_BASE_URL, getStoredSessions } from '../services/api'
import type { DataSource, SessionSummary } from '../types/api'

type Kind = 'readings' | 'features' | 'inferences' | 'alerts' | 'dependencies'
const labels: Record<Kind, string> = { readings: 'Export Sensor Data CSV', features: 'Export Feature CSV',
  inferences: 'Export Inference CSV', alerts: 'Export Alerts CSV', dependencies: 'Export Dependency Analysis CSV' }

export default function ReportDownload({ kind, report = false, sessionId }: { kind?: Kind; report?: boolean; sessionId?: string | null }) {
  const [open, setOpen] = useState(false)
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [selected, setSelected] = useState(sessionId ?? '')
  const [source, setSource] = useState<DataSource | ''>('')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  useEffect(() => { if (sessionId) setSelected(sessionId) }, [sessionId])
  useEffect(() => {
    if (!open) return
    let active = true
    const load = async () => {
      try {
        const rows: SessionSummary[] = []
        for (let offset = 0; offset < 500;) {
          const page = await getStoredSessions(offset, source)
          rows.push(...page.sessions)
          offset += page.sessions.length
          if (!page.sessions.length || offset >= page.total) break
        }
        if (active) setSessions(rows)
      } catch (reason) { if (active) setError(reason instanceof Error ? reason.message : 'Saved sessions unavailable') }
    }
    void load()
    return () => { active = false }
  }, [open, source])
  const show = () => { setError(null); setSuccess(null); setOpen(true); dialog.current?.showModal() }
  const close = () => { dialog.current?.close(); setOpen(false) }
  const download = async (type: 'pdf' | Kind) => {
    if (busy) return
    if (!selected) { setError('Select a saved session.'); return }
    if (start && end && start > end) { setError('Start must be before end.'); return }
    setBusy(true); setError(null); setSuccess(null)
    try {
      const query = new URLSearchParams()
      if (source) query.set('source', source)
      if (start) query.set('start', new Date(start).toISOString())
      if (end) query.set('end', new Date(end).toISOString())
      const suffix = type === 'pdf' ? 'condition.pdf' : `${type}.csv`
      const response = await fetch(`${API_BASE_URL}/api/reports/${encodeURIComponent(selected)}/${suffix}?${query}`, { cache: 'no-store', credentials: 'include' })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(typeof body?.detail === 'string' ? body.detail : `Download failed (HTTP ${response.status})`)
      }
      const blob = await response.blob()
      const address = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = address
      anchor.download = `edgegraph-${selected}-${suffix}`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      setTimeout(() => URL.revokeObjectURL(address), 1000)
      setSuccess(`${type === 'pdf' ? 'PDF report' : 'CSV export'} downloaded for session ${selected.slice(0, 8)}.`)
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Download failed') }
    finally { setBusy(false) }
  }
  return <><button ref={trigger} type="button" className="btn-secondary" onClick={show}>{report ? 'Generate Condition Report' : labels[kind!]}</button>
    <dialog ref={dialog} onClose={() => { setOpen(false); trigger.current?.focus() }} className="modal-dialog text-slate-100" aria-label="Report and export configuration">
      <h2 className="text-lg font-semibold">Report and export configuration</h2>
      <p className="mt-1 text-sm text-slate-400">Downloads use saved session records. No current sensor settings are substituted for historical values.</p>
      <div className="mt-4 grid gap-3"><label>Data source<select className="mt-1 block w-full" value={source} onChange={event => { setSource(event.target.value as DataSource | ''); setSelected('') }}><option value="">All sources</option><option value="SIMULATED">SIMULATED</option><option value="LIVE_HARDWARE">LIVE_HARDWARE</option></select></label>
        <label>Saved session<select className="mt-1 block w-full" value={selected} onChange={event => setSelected(event.target.value)}><option value="">Select a session</option>{sessions.map(item => <option key={item.session_id} value={item.session_id}>{item.session_id.slice(0, 8)} · {item.source} · {item.status}</option>)}</select></label>
        <div className="grid gap-3 sm:grid-cols-2"><label>From (optional)<input className="mt-1 block w-full" type="datetime-local" value={start} onChange={event => setStart(event.target.value)} /></label><label>To (optional)<input className="mt-1 block w-full" type="datetime-local" value={end} onChange={event => setEnd(event.target.value)} /></label></div>
      </div>
      <div className="mt-5 flex flex-wrap gap-2">{report && <button className="btn-primary" disabled={busy || !selected} onClick={() => void download('pdf')}>Download PDF report</button>}{kind && <button className="btn-primary" disabled={busy || !selected} onClick={() => void download(kind)}>{labels[kind]}</button>}<button className="btn-secondary" onClick={close} disabled={busy}>Close</button></div>
      {busy && <p role="status" className="loading-state mt-3">Preparing download…</p>}{error && <p role="alert" className="state-message mt-3" data-kind="error">{error}</p>}{success && <p role="status" className="state-message mt-3">{success}</p>}
    </dialog></>
}
