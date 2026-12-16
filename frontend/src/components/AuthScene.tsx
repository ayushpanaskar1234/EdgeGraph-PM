import { useEffect, useRef, useState } from 'react'

const machines = [
  { id: 'M01', name: 'Motor', x: 65, y: 162, kind: 'Physical sensor source' },
  { id: 'M02', name: 'Pump', x: 225, y: 72, kind: 'Virtual downstream machine' },
  { id: 'M03', name: 'Fan', x: 225, y: 252, kind: 'Virtual downstream machine' },
  { id: 'M04', name: 'Conveyor', x: 410, y: 162, kind: 'Virtual downstream machine' },
  { id: 'M05', name: 'Production Unit', x: 568, y: 162, kind: 'Virtual downstream machine' },
] as const
const edges = [
  { from: 'M01', to: 'M02', weight: '0.8' }, { from: 'M01', to: 'M03', weight: '0.6' },
  { from: 'M02', to: 'M04', weight: '0.7' }, { from: 'M03', to: 'M04', weight: '0.5' },
  { from: 'M04', to: 'M05', weight: '0.9' },
] as const
const byId = Object.fromEntries(machines.map(machine => [machine.id, machine])) as Record<string, typeof machines[number]>

function NetworkScene() {
  const [selected, setSelected] = useState('M01')
  const graphic = useRef<SVGSVGElement>(null)
  useEffect(() => {
    const update = () => {
      const svg = graphic.current
      if (!svg) return
      if (document.hidden || window.matchMedia('(prefers-reduced-motion: reduce)').matches) svg.pauseAnimations?.()
      else svg.unpauseAnimations?.()
    }
    update()
    document.addEventListener('visibilitychange', update)
    return () => document.removeEventListener('visibilitychange', update)
  }, [])
  const current = byId[selected]
  return <div className="auth-network-shell">
    <div className="auth-network-heading"><span>ILLUSTRATIVE NETWORK</span><span>05 MACHINES · 05 DEPENDENCIES</span></div>
    <svg ref={graphic} className="auth-network" viewBox="0 0 640 324" role="group" aria-label="Illustrative dependency graph: motor to pump and fan, both to conveyor, then production unit">
      <defs><marker id="auth-arrow" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M1 1 L7 4 L1 7" fill="none" stroke="#69b7d3" strokeWidth="1.4" /></marker></defs>
      {edges.map((edge, index) => {
        const from = byId[edge.from], to = byId[edge.to]
        const x1 = from.x + 27, x2 = to.x - 28
        const path = `M ${x1} ${from.y} Q ${(x1 + x2) / 2} ${(from.y + to.y) / 2} ${x2} ${to.y}`
        return <g key={`${edge.from}-${edge.to}`} className="auth-network-edge"><path d={path} markerEnd="url(#auth-arrow)" /><circle r="3" className="auth-flow-particle"><animateMotion dur={`${3.8 + index * .4}s`} begin={`${index * .6}s`} repeatCount="indefinite" path={path} /></circle><text x={(x1 + x2) / 2} y={(from.y + to.y) / 2 - 8}>{edge.weight}</text></g>
      })}
      {machines.map(machine => <g key={machine.id} role="button" tabIndex={0} aria-label={`${machine.id} ${machine.name}, ${machine.kind}`} data-selected={selected === machine.id} className="auth-machine-node" transform={`translate(${machine.x}, ${machine.y})`}
        onClick={() => setSelected(machine.id)} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setSelected(machine.id) } }}>
        <title>{machine.id} — {machine.name}: {machine.kind}</title><circle className="auth-node-halo" r="30" /><circle className="auth-node-disc" r="24" /><path d={machine.id === 'M01' ? 'M-9 0h18M0-9v18M-6-6l12 12M6-6L-6 6' : machine.id === 'M05' ? 'M-8 8V-8h16v16zM-3-8v16M3-8v16' : 'M-9 8V-2l9-6 9 6v10zM-4 2h8'} className="auth-node-icon" /><text className="auth-node-id" y="44">{machine.id}</text><text className="auth-node-name" y="58">{machine.name}</text>
      </g>)}
    </svg>
    <div className="auth-network-detail" role="status"><span className="auth-detail-dot" /><strong>{current.id} · {current.name}</strong><span>{current.kind}</span></div>
    <p className="auth-visual-note">Animated paths show the graph design only. They do not show live equipment activity.</p>
  </div>
}

const cards = [
  { id: 'vibration', title: 'Vibration Analysis', note: 'Per-axis signal features', icon: <path d="M2 15h5l3-8 4 17 4-13 3 4h5" /> },
  { id: 'ai', title: 'AI Diagnostics', note: 'Experimental anomaly model', icon: <><path d="M3 5h18v14H3zM7 10h3m4 0h3M7 15h10" /><circle cx="19" cy="15" r="1" /></> },
  { id: 'graph', title: 'Graph Intelligence', note: 'Potential downstream impact', icon: <><circle cx="6" cy="12" r="2" /><circle cx="18" cy="6" r="2" /><circle cx="18" cy="18" r="2" /><path d="M8 11l8-4M8 13l8 4" /></> },
  { id: 'alerts', title: 'Real-Time Alerts', note: 'Measured recovery states', icon: <><path d="M6 17h12l-2-3V9a4 4 0 0 0-8 0v5zM10 20h4" /><circle cx="19" cy="5" r="2" /></> },
] as const

export default function AuthScene() {
  return <section className="auth-story" aria-label="EdgeGraph-PM introduction">
    <div className="auth-brand"><svg viewBox="0 0 48 48" aria-hidden="true"><path d="M7 35V13l17-9 17 9v22l-17 9z" /><path d="M15 24h18M24 15v18M15 24l9-9 9 9-9 9z" /></svg><div><strong>EdgeGraph<span>-PM</span></strong><small>ACADEMIC MONITORING PROTOTYPE</small></div></div>
    <div className="auth-story-copy"><p className="auth-kicker"><span /> INDUSTRIAL INTELLIGENCE PLATFORM</p><h1>Intelligent Machine<br /><em>Condition Monitoring</em></h1><p className="auth-tagline">Sense. Analyse. Anticipate.</p><p className="auth-story-body">Explore vibration signals, experimental AI diagnostics, alerts, and the potential effect of a motor event across a connected machine network.</p></div>
    <NetworkScene />
    <div className="auth-feature-grid" aria-label="Illustrative platform features">{cards.map(card => <div className="auth-feature-card" tabIndex={0} key={card.id}><span className={`auth-feature-icon auth-feature-${card.id}`}><svg viewBox="0 0 28 28" aria-hidden="true">{card.icon}</svg></span><div><strong>{card.title}</strong><small>{card.note}</small></div></div>)}</div>
  </section>
}
