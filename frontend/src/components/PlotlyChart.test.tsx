// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PlotlyChart, { type ChartTrace } from './PlotlyChart'
import Plotly from 'plotly.js-basic-dist-min'

vi.mock('plotly.js-basic-dist-min', () => ({ default: { react: vi.fn(), purge: vi.fn(), Plots: { resize: vi.fn() } } }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

const series = (last: number): ChartTrace[] => [{ x: [0, last], y: [1, 2], name: 'X', mode: 'lines', type: 'scatter', line: { color: '#38bdf8' } }]

it('offers only time ranges present in retained history and freezes its display without changing data', () => {
  const { rerender } = render(<PlotlyChart traces={series(15)} xTitle="Source time" yTitle="g" label="Test vibration" timeControls />)
  expect(screen.getByRole('button', { name: 'Last 10s' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Last 30s' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Pause display' }))
  rerender(<PlotlyChart traces={series(45)} xTitle="Source time" yTitle="g" label="Test vibration" timeControls />)
  expect(screen.getByText('Available history: 15.0 s')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Last 30s' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Resume display' }))
  expect(screen.getByRole('button', { name: 'Last 30s' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Fullscreen chart' }))
  expect(screen.getByRole('button', { name: 'Exit fullscreen' })).toBeTruthy()
})

it('updates chart ink when the appearance changes', async () => {
  document.documentElement.dataset.theme = 'dark'
  render(<PlotlyChart traces={series(15)} xTitle="Time" yTitle="g" label="Theme chart" />)
  await waitFor(() => expect(Plotly.react).toHaveBeenCalled())
  document.documentElement.dataset.theme = 'light'
  window.dispatchEvent(new Event('edgegraph:theme'))
  await waitFor(() => expect(Plotly.react).toHaveBeenLastCalledWith(expect.anything(), expect.anything(), expect.objectContaining({ font: expect.objectContaining({ color: '#1e293b' }) }), expect.anything()))
})
