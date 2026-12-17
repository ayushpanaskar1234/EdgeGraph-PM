import { useEffect, useRef, useState } from 'react'
import cytoscape from 'cytoscape'
import type { GraphSnapshot, GraphTraversal } from '../types/api'
import { machineIconDataUri } from './machineIcons'

interface Props { graph: GraphSnapshot; selected: string; onSelect: (id: string) => void; traversal: GraphTraversal | null; traversalStep?: number; resetViewKey?: number }

const positions: Record<string, { x: number; y: number }> = {
  M01: { x: 75, y: 170 }, M02: { x: 265, y: 65 }, M03: { x: 265, y: 275 },
  M04: { x: 455, y: 170 }, M05: { x: 650, y: 170 },
}

export default function GraphCanvas({ graph, selected, onSelect, traversal, traversalStep, resetViewKey = 0 }: Props) {
  const [light, setLight] = useState(() => document.documentElement.dataset.theme === 'light')
  useEffect(() => { const changed = () => setLight(document.documentElement.dataset.theme === 'light'); window.addEventListener('edgegraph:theme', changed); return () => window.removeEventListener('edgegraph:theme', changed) }, [])
  const container = useRef<HTMLDivElement>(null)
  const instance = useRef<cytoscape.Core | null>(null)
  const selectRef = useRef(onSelect)
  useEffect(() => { selectRef.current = onSelect }, [onSelect])

  useEffect(() => {
    if (!container.current) return
    const cy = cytoscape({ container: container.current,
      elements: [
        ...graph.nodes.map(node => ({ data: { id: node.machine_id, label: `${node.machine_id}\n${node.name}`, icon: machineIconDataUri(node.machine_id) }, position: positions[node.machine_id] })),
        ...graph.edges.map(edge => ({ data: { id: `${edge.source}-${edge.target}`, source: edge.source, target: edge.target, label: edge.weight.toFixed(1) } })),
      ], layout: { name: 'preset', fit: true, padding: 55 },
      style: [
        { selector: 'node', style: { 'background-color': light ? '#c9e4ee' : '#223b4e', 'background-image': 'data(icon)', 'background-fit': 'none', 'background-width': 43, 'background-height': 43, label: 'data(label)', color: light ? '#122337' : '#f8fafc', 'text-wrap': 'wrap', 'text-valign': 'bottom', 'text-margin-y': 31, 'font-size': 12, 'font-weight': 700, width: 72, height: 72, 'border-width': 2, 'border-color': '#94a3b8' } },
        { selector: 'node.physical', style: { shape: 'round-rectangle', 'border-style': 'solid' } },
        { selector: 'node.virtual', style: { shape: 'ellipse', 'border-style': 'dashed' } },
        { selector: 'node.normal', style: { 'background-color': '#145b53', 'border-color': '#34d399' } },
        { selector: 'node.anomaly, node.source', style: { 'background-color': '#6d2538', 'border-color': '#fb7185' } },
        { selector: 'node.affected', style: { 'background-color': '#6a4625', 'border-color': '#fbbf24' } },
        { selector: 'node.selected', style: { 'border-width': 5, 'border-color': '#67e8f9', 'overlay-color': '#67e8f9', 'overlay-opacity': .12, 'overlay-padding': 10 } },
        { selector: 'node.traversed', style: { 'overlay-color': '#a78bfa', 'overlay-opacity': .24, 'overlay-padding': 10 } },
        { selector: 'edge', style: { width: 2.5, 'line-color': light ? '#476579' : '#7994a9', 'target-arrow-color': light ? '#476579' : '#7994a9', 'target-arrow-shape': 'triangle', 'arrow-scale': 1.25, 'curve-style': 'bezier', label: 'data(label)', color: light ? '#122337' : '#f0f9ff', 'font-size': 12, 'font-weight': 700, 'text-background-color': light ? '#e8f4f8' : '#102337', 'text-background-opacity': 1, 'text-background-padding': '5px', 'text-border-color': '#486b80', 'text-border-width': 1 } },
        { selector: 'edge.impact', style: { 'line-color': '#f59e0b', 'target-arrow-color': '#f59e0b', width: 4 } },
        { selector: 'edge.traversed', style: { 'line-color': '#a78bfa', 'target-arrow-color': '#a78bfa', 'line-style': 'dashed', width: 5 } },
      ],
    })
    cy.on('tap', 'node', event => selectRef.current(event.target.id()))
    instance.current = cy
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => cy.resize()) : null
    if (container.current) observer?.observe(container.current)
    return () => { observer?.disconnect(); cy.destroy(); instance.current = null }
  }, [graph.graph_id, graph.graph_version, light])

  useEffect(() => { if (resetViewKey > 0) instance.current?.fit(undefined, 35) }, [resetViewKey])

  useEffect(() => {
    const cy = instance.current
    if (!cy) return
    for (const node of graph.nodes) {
      const element = cy.getElementById(node.machine_id)
      element.removeClass('physical virtual normal anomaly source affected selected traversed')
      element.addClass(node.machine_type === 'PHYSICAL' ? 'physical' : 'virtual')
      if (node.actual_condition === 'NORMAL') element.addClass('normal')
      if (node.actual_condition === 'ANOMALY') element.addClass('anomaly')
      if (node.dependency_impact_state === 'ANOMALY_SOURCE') element.addClass('source')
      if (node.dependency_impact_state === 'POTENTIALLY_AFFECTED') element.addClass('affected')
      if (node.machine_id === selected) element.addClass('selected')
      if (traversal?.ordered.slice(0, traversalStep ?? traversal.ordered.length).includes(node.machine_id)) element.addClass('traversed')
    }
    const strongest = new Set(graph.impact.affected.flatMap(item => item.strongest_path.slice(1).map((id, index) => `${item.strongest_path[index]}-${id}`)))
    for (const edge of graph.edges) {
      const element = cy.getElementById(`${edge.source}-${edge.target}`)
      element.removeClass('impact traversed')
      if (graph.impact.availability === 'ACTIVE' && strongest.has(element.id())) element.addClass('impact')
      const visited = traversal?.ordered.slice(0, traversalStep ?? traversal.ordered.length) ?? []
      if (visited.includes(edge.source) && visited.includes(edge.target) && traversal?.tree_edges.some(item => item.source === edge.source && item.target === edge.target)) element.addClass('traversed')
    }
  }, [graph, selected, traversal, traversalStep])

  return <div className="relative"><div ref={container} role="img" aria-label="Directed machine dependency graph with five machines; select a machine using the buttons below" className="h-[460px] w-full rounded-xl border border-slate-700 bg-slate-950" /><div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Select machine">{graph.nodes.map(node => <button key={node.machine_id} type="button" className="btn-secondary" aria-pressed={selected === node.machine_id} onClick={() => onSelect(node.machine_id)}>{node.machine_id} · {node.name}</button>)}</div><div className="mt-3 flex flex-wrap gap-2"><button type="button" className="btn-secondary" onClick={() => instance.current?.zoom({ level: Math.min(3, instance.current.zoom() * 1.2), renderedPosition: { x: 300, y: 170 } })}>Zoom in</button><button type="button" className="btn-secondary" onClick={() => instance.current?.zoom({ level: Math.max(.3, instance.current.zoom() / 1.2), renderedPosition: { x: 300, y: 170 } })}>Zoom out</button><button type="button" className="btn-secondary" onClick={() => instance.current?.fit(undefined, 55)}>Fit graph</button></div></div>
}
