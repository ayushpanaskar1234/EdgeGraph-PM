// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { TemperatureAdvisoryPanel } from './WorkspacePages'
import type { TemperatureAdvisory } from '../types/api'

afterEach(cleanup)

const advisory: TemperatureAdvisory = {
  state: 'WARNING', machine_id: 'M01', session_id: 'synthetic-1', source: 'SIMULATED',
  latest_temperature_c: 41.2, warning_threshold_c: 40, clear_threshold_c: 38,
  configuration_provenance: 'SYNTHETIC_DEMONSTRATION', evaluated_at: '2026-12-11T06:00:00Z',
  suggested_inspection: 'Inspect the synthetic temperature trend and configured threshold.', reason: null,
}

describe('rule-based temperature advisory', () => {
  it('shows the backend warning, thresholds, and synthetic provenance without calling it an ML result', () => {
    render(<TemperatureAdvisoryPanel advisory={advisory} />)
    const panel = screen.getByRole('region', { name: 'Temperature advisory' })
    expect(panel.textContent).toContain('WARNING')
    expect(panel.textContent).toContain('40 °C')
    expect(panel.textContent).toContain('38 °C')
    expect(panel.textContent).toContain('SYNTHETIC_DEMONSTRATION')
    expect(panel.textContent).toContain('Independent of Isolation Forest')
  })

  it('does not present a stale or absent temperature as current', () => {
    const { rerender } = render(<TemperatureAdvisoryPanel advisory={{ ...advisory, state: 'STALE', reason: 'Temperature reading is stale' }} />)
    expect(screen.getByText(/Current reading stale/)).toBeTruthy()
    rerender(<TemperatureAdvisoryPanel advisory={null} />)
    expect(screen.getByText('Unavailable')).toBeTruthy()
    expect(screen.queryByText(/41.20 °C/)).toBeNull()
  })

  it('labels physical warning as experimental and uncalibrated', () => {
    render(<TemperatureAdvisoryPanel advisory={{ ...advisory, source: 'LIVE_HARDWARE', configuration_provenance: 'EXPERIMENTAL — UNCALIBRATED TEMPERATURE' }} />)
    expect(screen.getByText('EXPERIMENTAL — UNCALIBRATED TEMPERATURE')).toBeTruthy()
    expect(screen.getByText(/Experimental demonstration warning at 40 °C/)).toBeTruthy()
  })
})
