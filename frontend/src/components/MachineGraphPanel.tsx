import { useEffect, useRef, useState } from 'react'
import { getGraphMachine, getGraphTraversal } from '../services/api'
import type { GraphMachineDetail, GraphSnapshot, GraphTraversal } from '../types/api'
import GraphCanvas from './GraphCanvas'
import StatusBadge from './ui/StatusBadge'
import { useModalFocus } from './ui/useModalFocus'
import { readPreferences, savePreferences } from '../services/preferences'

const speedMs = (value: number) => value === .5 ? 1200 : value === 2 ? 350 : value === 5 ? 160 : 800
const playbackSpeed = (ms: number) => ms === 1200 ? .5 : ms === 350 ? 2 : ms === 160 ? 5 : 1

export default function MachineGraphPanel({ graph }: { graph: GraphSnapshot }) {
  const [selected, setSelected] = useState('M01')
  const [start, setStart] = useState('M01')
  const [algorithm, setAlgorithm] = useState<'BFS' | 'DFS'>('BFS')
  const [traversal, setTraversal] = useState<GraphTraversal | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [detail, setDetail] = useState<GraphMachineDetail | null>(null)
  const [resetViewKey, setResetViewKey] = useState(0)
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(() => speedMs(readPreferences(document.documentElement.dataset.userId ?? 'local').graphPlaybackSpeed))
  useEffect(() => { const changed = () => setSpeed(speedMs(readPreferences(document.documentElement.dataset.userId ?? 'local').graphPlaybackSpeed)); window.addEventListener('edgegraph:preferences', changed); return () => window.removeEventListener('edgegraph:preferences', changed) }, [])
  const [fullscreen, setFullscreen] = useState(false)
  const graphDialog = useRef<HTMLElement>(null)
  useModalFocus(fullscreen, graphDialog, () => setFullscreen(false))
  const reducedMotion = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  useEffect(() => {
    if (!playing || !traversal || step >= traversal.ordered.length) return
    const timer = window.setInterval(() => {
      if (document.hidden) return
      setStep(current => { if (current >= traversal.ordered.length - 1) { setPlaying(false); return traversal.ordered.length }; return current + 1 })
    }, speed)
    return () => clearInterval(timer)
  }, [playing, traversal, step, speed])
  useEffect(() => { if (!graph.nodes.some(node => node.machine_id === selected)) setSelected(graph.nodes[0]?.machine_id ?? '') }, [graph, selected])
  useEffect(() => { let active = true; void getGraphMachine(selected).then(value => { if (active) setDetail(value) }).catch(() => { if (active) setDetail(null) }); return () => { active = false } }, [selected])
  const machine = graph.nodes.find(node => node.machine_id === selected)
  const upstream = graph.edges.filter(edge => edge.target === selected).map(edge => edge.source)
  const downstream = graph.edges.filter(edge => edge.source === selected).map(edge => edge.target)
  const affected = graph.impact.affected.filter(item => item.relationship !== 'SOURCE' && item.dependency_impact_index > 0)
    .sort((a, b) => b.dependency_impact_index - a.dependency_impact_index || a.machine_id.localeCompare(b.machine_id))
  const run = async () => {
    setBusy(true); setError(null)
    try { setTraversal(await getGraphTraversal(start, algorithm)); setStep(0); setPlaying(!reducedMotion) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Traversal failed') }
    finally { setBusy(false) }
  }
  return <section className="space-y-5" aria-label="Machine Dependency Network">
    <div><h2 className="text-lg font-semibold">Machine Dependency Network</h2><p className="mt-1 text-sm text-slate-400">Example directed dependencies; arrows point from a machine to a dependent machine. Weights are demonstration parameters.</p></div>
    <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
      <article ref={graphDialog} tabIndex={fullscreen ? -1 : undefined} role={fullscreen ? 'dialog' : undefined} aria-modal={fullscreen ? true : undefined} aria-label={fullscreen ? 'Fullscreen machine graph' : undefined} className={fullscreen ? 'panel graph-fullscreen' : 'panel'}><div className="flex justify-end"><button type="button" className="btn-secondary" onClick={() => setFullscreen(!fullscreen)}>{fullscreen ? 'Exit fullscreen' : 'Fullscreen graph'}</button></div><GraphCanvas graph={graph} selected={selected} onSelect={setSelected} traversal={traversal} traversalStep={step} resetViewKey={resetViewKey} /><div className="mt-3 flex flex-wrap items-center justify-between gap-2"><p className="text-xs text-slate-300">Legend: rectangular M01 = physical test machine; circles = virtual. Green = evaluated normal; red = anomaly source; amber = potentially affected; gray = unmonitored or unavailable. Purple dashed edges = traversal.</p><button type="button" onClick={() => { setSelected('M01'); setStart('M01'); setTraversal(null); setStep(0); setPlaying(false); setResetViewKey(value => value + 1) }} className="btn-secondary shrink-0">Reset view</button></div></article>
      <article className="panel"><h3 className="font-semibold">Machine details</h3><label className="mt-4 block text-sm">Inspect machine<select aria-label="Inspect machine" value={selected} onChange={event => setSelected(event.target.value)} className="mt-1 block w-full rounded border border-slate-600 bg-slate-900 p-2">{graph.nodes.map(node => <option key={node.machine_id} value={node.machine_id}>{node.machine_id} · {node.name}</option>)}</select></label>{machine && <><div className="mt-3 flex flex-wrap gap-2"><StatusBadge status={machine.machine_type === 'PHYSICAL' ? 'PHYSICAL' : 'VIRTUAL'} /><StatusBadge status={machine.dependency_impact_state} /></div><dl className="mt-4 grid grid-cols-2 gap-2 text-sm"><dt>Name</dt><dd>{machine.name}</dd><dt>Type</dt><dd>{machine.machine_type}</dd><dt>Monitoring</dt><dd>{machine.monitoring_capability}</dd><dt>Actual condition</dt><dd>{machine.actual_condition}</dd><dt>Direct upstream</dt><dd>{upstream.join(', ') || 'None'}</dd><dt>Direct downstream</dt><dd>{downstream.join(', ') || 'None'}</dd><dt>Current impact state</dt><dd>{machine.dependency_impact_state}</dd><dt>Impact index</dt><dd>{machine.dependency_impact_index?.toFixed(3) ?? 'Unavailable'}</dd><dt>Strongest path</dt><dd>{machine.strongest_path?.join(' → ') ?? 'None'}</dd></dl></>}{machine?.machine_type === 'VIRTUAL' && <p className="mt-4 text-sm text-amber-200">Virtual demonstration machine. No physical sensor measurements are available.</p>}<p className="mt-4 text-xs text-slate-400">Directly reachable: {detail?.reachable_downstream.join(', ') || 'None'}. All upstream: {detail?.upstream.join(', ') || 'None'}.</p></article>
    </div>
    <article className="panel"><h3 className="font-semibold">Graph traversal</h3><div className="mt-3 flex flex-wrap items-end gap-3"><label className="text-sm">Start machine<select aria-label="Start machine" value={start} onChange={event => setStart(event.target.value)} className="mt-1 block rounded border border-slate-600 bg-slate-900 p-2">{graph.nodes.map(node => <option key={node.machine_id} value={node.machine_id}>{node.machine_id}</option>)}</select></label><label className="text-sm">Algorithm<select aria-label="Algorithm" value={algorithm} onChange={event => setAlgorithm(event.target.value as 'BFS' | 'DFS')} className="mt-1 block rounded border border-slate-600 bg-slate-900 p-2"><option value="BFS">Breadth-first search (BFS)</option><option value="DFS">Depth-first search (DFS)</option></select></label><button disabled={busy} onClick={() => void run()} className="btn-primary">Run Traversal</button><button onClick={() => { setTraversal(null); setStep(0); setPlaying(false) }} className="btn-secondary">Clear Traversal</button></div>{error && <p role="alert" className="mt-2 text-rose-300">{error}</p>}{traversal && <><div className="mt-3 flex flex-wrap items-center gap-2 text-sm"><button type="button" className="btn-secondary" onClick={() => setPlaying(!playing)} disabled={reducedMotion || step >= traversal.ordered.length}>{playing ? 'Pause' : 'Play'}</button><button type="button" className="btn-secondary" onClick={() => { setPlaying(false); setStep(Math.max(0, step - 1)) }} disabled={step === 0}>Previous</button><button type="button" className="btn-secondary" onClick={() => { setPlaying(false); setStep(Math.min(traversal.ordered.length, step + 1)) }} disabled={step >= traversal.ordered.length}>Next</button><button type="button" className="btn-secondary" onClick={() => { setPlaying(false); setStep(0) }}>Reset steps</button><label>Speed <select aria-label="Traversal speed" value={speed} onChange={event => { const next = Number(event.target.value); setSpeed(next); const id = document.documentElement.dataset.userId ?? 'local'; savePreferences(id, { ...readPreferences(id), graphPlaybackSpeed: playbackSpeed(next) }) }}><option value={1200}>Slow</option><option value={800}>Normal</option><option value={350}>Fast</option><option value={160}>Very fast</option></select></label><span>Step {step} / {traversal.ordered.length}</span></div><p className="mt-3 text-sm">Visited: {traversal.ordered.slice(0, step).join(' → ') || 'None yet'} · Current: {traversal.ordered[step - 1] ?? '—'}</p><details className="mt-3 text-xs text-slate-400"><summary>Backend traversal and shortest depths</summary>{traversal.algorithm}: {traversal.ordered.join(' → ')} · {traversal.ordered.map(id => `${id} ${traversal.shortest_distances[id]}`).join(', ')}</details></>}</article>
    <article className="rounded-2xl border border-slate-700 bg-slate-800/50 p-5"><h3 className="font-semibold">Potential downstream impact</h3><p className="mt-2 text-sm text-slate-300">{graph.impact.availability === 'UNAVAILABLE' ? 'Dependency impact cannot currently be evaluated.' : graph.impact.availability === 'NO_ACTIVE_IMPACT' ? 'No active anomaly-driven dependency impact.' : graph.impact.availability === 'PENDING_CONFIRMATION' ? 'Anomaly confirmation pending; no confirmed downstream impact.' : `Confirmed event ${graph.impact.event_id} · ${graph.impact.source} · session ${graph.impact.session_id}`}</p>{graph.impact.source === 'LIVE_HARDWARE' && <p className="mt-2 text-xs text-amber-200">Experimental physical model: potential dependency impacts only; downstream failures are not measured.</p>}{graph.impact.reason && <p className="mt-2 text-xs text-amber-200">{graph.impact.reason}</p>}{graph.impact.availability === 'ACTIVE' && <div className="mt-4 overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr><th className="pb-2">Machine</th><th>Dependency</th><th>Impact index</th><th>Strongest path</th><th>State</th></tr></thead><tbody>{affected.map(item => <tr key={item.machine_id} className="border-t border-slate-700"><td className="py-2">{item.machine_id}</td><td>{item.relationship}</td><td>{item.dependency_impact_index.toFixed(3)}</td><td>{item.strongest_path.join(' → ')}</td><td>POTENTIALLY_AFFECTED</td></tr>)}</tbody></table></div>}<p className="mt-3 text-xs text-slate-400">Dependency impact is calculated from configured example relationships. It is not a failure probability or confirmed equipment fault.</p></article>
  </section>
}
