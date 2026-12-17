import type { GraphSnapshot } from '../types/api'
import { machineIconDataUri } from './machineIcons'

const positions: Record<string, [number, number]> = { M01: [36, 94], M02: [163, 35], M03: [163, 155], M04: [299, 94], M05: [428, 94] }

export default function NetworkPreview({ graph }: { graph: GraphSnapshot | null }) {
  if (!graph) return <p className="state-message">Dependency network unavailable.</p>
  return <svg className="network-preview" viewBox="0 0 466 206" role="img" aria-label="Current directed dependency network preview">
    <defs><marker id="preview-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M1 1 L6 3.5 L1 6" fill="none" stroke="#6ec9dc" /></marker></defs>
    {graph.edges.map(edge => { const from = positions[edge.source], to = positions[edge.target]; if (!from || !to) return null; return <g key={`${edge.source}-${edge.target}`}><path d={`M ${from[0] + 22} ${from[1]} L ${to[0] - 23} ${to[1]}`} stroke="#4a8aa0" strokeWidth="1.5" markerEnd="url(#preview-arrow)" /><text x={(from[0] + to[0]) / 2} y={(from[1] + to[1]) / 2 - 6} textAnchor="middle" fill="#9fc9d7" fontSize="10">{edge.weight.toFixed(1)}</text></g> })}
    {graph.nodes.map(node => { const point = positions[node.machine_id]; if (!point) return null; const state = node.dependency_impact_state === 'POTENTIALLY_AFFECTED' ? '#fbbf24' : node.actual_condition === 'ANOMALY' ? '#fb7185' : node.actual_condition === 'NORMAL' ? '#34d399' : '#85a3b5'; return <g key={node.machine_id} transform={`translate(${point[0]},${point[1]})`}>{node.machine_type === 'PHYSICAL' ? <rect x="-21" y="-21" width="42" height="42" rx="9" fill="#17384b" stroke={state} strokeWidth="2" /> : <circle r="21" fill="#17384b" stroke={state} strokeWidth="2" />}<image href={machineIconDataUri(node.machine_id)} x="-15" y="-15" width="30" height="30" /><text y="33" fill="#e7f6fc" fontSize="10" fontWeight="700" textAnchor="middle">{node.machine_id}</text><text y="45" fill="#a5c2d0" fontSize="9" textAnchor="middle">{node.name}</text></g> })}
  </svg>
}
