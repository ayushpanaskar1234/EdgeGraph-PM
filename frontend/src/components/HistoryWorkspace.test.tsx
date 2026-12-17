// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import HistoryWorkspace from './HistoryWorkspace'

vi.mock('./PersistencePanel', () => ({ default: () => <div>Saved session browser</div> }))
vi.mock('./ComparativeAnalytics', () => ({ default: () => <div>Comparison selector</div> }))
vi.mock('./notifications/NotificationHistory', () => ({ default: () => <div>Saved alert browser</div> }))
afterEach(cleanup)

it('keeps all historical tools under one route with keyboard-operable tabs', async () => {
  render(<HistoryWorkspace database={null} />)
  expect(screen.getByText('Saved alert browser')).toBeTruthy()
  const alerts = screen.getByRole('tab', { name: 'Alerts' })
  alerts.focus()
  fireEvent.keyDown(alerts, { key: 'ArrowRight' })
  expect(screen.getByText('Saved session browser')).toBeTruthy()
  expect(document.activeElement).toBe(screen.getByRole('tab', { name: 'Session History' }))
  fireEvent.click(screen.getByRole('tab', { name: 'Comparative Analytics' }))
  expect(await screen.findByText('Comparison selector')).toBeTruthy()
  expect(screen.queryByText('Saved alert browser')).toBeNull()
})
