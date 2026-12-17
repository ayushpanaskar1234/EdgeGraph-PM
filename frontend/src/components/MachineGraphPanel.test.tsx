// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import MachineGraphPanel from './MachineGraphPanel'
import type { GraphSnapshot } from '../types/api'
import { getGraphTraversal } from '../services/api'
import { machineIconDataUri } from './machineIcons'

vi.mock('../services/api', () => ({ getGraphTraversal: vi.fn(), getGraphMachine: vi.fn().mockResolvedValue(null) }))
vi.mock('./GraphCanvas', () => ({ default: ({ graph }: { graph: GraphSnapshot }) => <div data-testid="graph-canvas">{graph.nodes.map(node => `${node.machine_id}:${node.machine_type}`).join(' ')} · {graph.edges.map(edge => `${edge.source}>${edge.target}:${edge.weight}`).join(' ')}</div> }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

const graph: GraphSnapshot = {
  graph_id: 'demo', graph_version: '1', evaluated_at: '2026-12-11T00:00:00Z', historical: false, assumption: 'Example',
  nodes: ['M01', 'M02', 'M03', 'M04', 'M05'].map((id, index) => ({ machine_id: id, name: ['DC Motor', 'Pump', 'Fan', 'Conveyor', 'Production Unit'][index], category: 'Demo', machine_type: index ? 'VIRTUAL' : 'PHYSICAL', monitoring_capability: index ? 'NOT_MONITORED' : 'SENSOR_MONITORED', actual_condition: index ? 'NOT_MONITORED' : 'ANOMALY', dependency_impact_state: index ? 'POTENTIALLY_AFFECTED' : 'ANOMALY_SOURCE', dependency_impact_index: [1, .8, .6, .56, .504][index], strongest_path: index ? ['M01', id] : ['M01'], source: index ? null : 'SIMULATED', session_id: index ? null : 's1' })),
  edges: [{ source: 'M01', target: 'M02', weight: .8 }, { source: 'M01', target: 'M03', weight: .6 }, { source: 'M02', target: 'M04', weight: .7 }, { source: 'M03', target: 'M04', weight: .5 }, { source: 'M04', target: 'M05', weight: .9 }],
  impact: { availability: 'ACTIVE', reason: null, source_machine_id: 'M01', machine_condition: 'ANOMALY', event_id: 'e1', event_status: 'ACTIVE', source: 'SIMULATED', session_id: 's1', evaluated_at: '2026-12-11T00:00:00Z', historical: false, limitation: 'Example', affected: [
    { machine_id: 'M01', dependency_impact_index: 1, strongest_path: ['M01'], dependency_depth: 0, relationship: 'SOURCE' },
    { machine_id: 'M02', dependency_impact_index: .8, strongest_path: ['M01', 'M02'], dependency_depth: 1, relationship: 'DIRECT' },
    { machine_id: 'M04', dependency_impact_index: .56, strongest_path: ['M01', 'M02', 'M04'], dependency_depth: 2, relationship: 'INDIRECT' },
  ] },
}

it('renders backend machines, edge weights, and actual impact without virtual readings', () => {
  render(<MachineGraphPanel graph={graph} />)
  expect(screen.getByTestId('graph-canvas').textContent).toContain('M01:PHYSICAL')
  expect(screen.getByTestId('graph-canvas').textContent).toContain('M02:VIRTUAL')
  expect(screen.getByTestId('graph-canvas').textContent).toContain('M01>M02:0.8')
  expect(screen.getByText('0.560')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Inspect machine'), { target: { value: 'M02' } })
  expect(screen.getByText('Virtual demonstration machine. No physical sensor measurements are available.')).toBeTruthy()
  expect(screen.getAllByText('NOT_MONITORED')).toHaveLength(2)
})

it('calls BFS and DFS API and renders ordered traversal', async () => {
  vi.mocked(getGraphTraversal).mockResolvedValue({ start_machine_id: 'M01', algorithm: 'BFS', ordered: ['M01', 'M02', 'M03', 'M04', 'M05'], tree_edges: [], reachable_downstream: ['M02', 'M03', 'M04', 'M05'], shortest_distances: { M01: 0, M02: 1, M03: 1, M04: 2, M05: 3 } })
  render(<MachineGraphPanel graph={graph} />)
  fireEvent.click(screen.getByText('Run Traversal'))
  await waitFor(() => expect(getGraphTraversal).toHaveBeenCalledWith('M01', 'BFS'))
  expect(await screen.findByText(/BFS: M01 → M02 → M03 → M04 → M05/)).toBeTruthy()
  expect(screen.getByText('Step 0 / 5')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(screen.getByText(/Visited: M01/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
  expect(screen.getByText('Step 0 / 5')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Algorithm'), { target: { value: 'DFS' } })
  fireEvent.click(screen.getByText('Run Traversal'))
  await waitFor(() => expect(getGraphTraversal).toHaveBeenCalledWith('M01', 'DFS'))
  fireEvent.click(screen.getByText('Clear Traversal'))
  expect(screen.queryByText(/BFS: M01 →/)).toBeNull()
  fireEvent.change(screen.getByLabelText('Inspect machine'), { target: { value: 'M02' } })
  fireEvent.click(screen.getByRole('button', { name: 'Reset view' }))
  expect((screen.getByLabelText('Inspect machine') as HTMLSelectElement).value).toBe('M01')
})

it('separates no active and unavailable impact', () => {
  const { rerender } = render(<MachineGraphPanel graph={{ ...graph, impact: { ...graph.impact, availability: 'NO_ACTIVE_IMPACT', affected: [] } }} />)
  expect(screen.getByText('No active anomaly-driven dependency impact.')).toBeTruthy()
  rerender(<MachineGraphPanel graph={{ ...graph, impact: { ...graph.impact, availability: 'UNAVAILABLE', affected: [] } }} />)
  expect(screen.getByText('Dependency impact cannot currently be evaluated.')).toBeTruthy()
})

it('closes fullscreen graph on Escape and restores its launch control', () => {
  render(<MachineGraphPanel graph={graph} />)
  const launch = screen.getByRole('button', { name: 'Fullscreen graph' })
  launch.focus()
  fireEvent.click(launch)
  expect(screen.getByRole('dialog', { name: 'Fullscreen machine graph' })).toBeTruthy()
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: 'Fullscreen machine graph' })).toBeNull()
  expect(document.activeElement).toBe(launch)
})

it('provides a distinct inline SVG for each documented machine', () => {
  const icons = ['M01', 'M02', 'M03', 'M04', 'M05'].map(machineIconDataUri)
  expect(new Set(icons).size).toBe(5)
  for (const icon of icons) expect(decodeURIComponent(icon)).toContain('<svg xmlns="http://www.w3.org/2000/svg"')
})
