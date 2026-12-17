// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import HistoricalReplay from './HistoricalReplay'
import type { ReplayStatus } from '../services/api'

vi.mock('../services/api', () => ({ getReplaySessions: vi.fn().mockResolvedValue({ sessions: [] }), getReplayDetail: vi.fn().mockResolvedValue(null), selectReplay: vi.fn(), commandReplay: vi.fn() }))
vi.mock('./VibrationChart', () => ({ default: () => <div>Vibration chart</div> }))
vi.mock('./TemperatureChart', () => ({ default: () => <div>Temperature chart</div> }))
vi.mock('./FFTChart', () => ({ default: () => <div>FFT chart</div> }))
afterEach(cleanup)

const status: ReplayStatus = { source: 'REPLAYED', original_session_id: 'saved-1', playback_id: 'replay-1', original_source: 'LIVE_HARDWARE', state: 'PLAYING', reason: null, speed: 2, position_ms: 3000, elapsed_ms: 3000, duration_ms: 10000, recorded_operating_state: 'STEADY_RUNNING', delivered_readings: 50, analysis_state: 'WAITING_FOR_DATA', feature: null, fft: null, assessment: { state: 'UNAVAILABLE', reason: 'Waiting for sufficient data' }, impact: [], vibration: [], temperature: [] }

it('labels replay as offline and hides shared playback controls from viewers', () => {
  render(<HistoricalReplay role="VIEWER" status={status} changed={() => {}} />)
  expect(screen.getByText(/REPLAYED · saved source time/)).toBeTruthy()
  expect(screen.getByText(/Recorded state STEADY_RUNNING/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Pause' })).toBeNull()
  expect(screen.getByText(/Waiting for sufficient recorded-time data/)).toBeTruthy()
})
