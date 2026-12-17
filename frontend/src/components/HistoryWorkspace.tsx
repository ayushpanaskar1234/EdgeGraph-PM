import { lazy, Suspense, useState } from 'react'
import type { DatabaseStatus, TemperatureAdvisory } from '../types/api'
import NotificationHistory from './notifications/NotificationHistory'
import PersistencePanel from './PersistencePanel'
import HistoricalReplay from './HistoricalReplay'
import type { ReplayStatus } from '../services/api'

const ComparativeAnalytics = lazy(() => import('./ComparativeAnalytics'))
const tabs = [
  { id: 'alerts', title: 'Alerts' },
  { id: 'sessions', title: 'Session History' },
  { id: 'comparison', title: 'Comparative Analytics' },
  { id: 'replay', title: 'Historical Replay' },
] as const
type Tab = typeof tabs[number]['id']

export default function HistoryWorkspace({ database, advisory, replay = null, role = 'VIEWER', onReplayChanged = () => {} }: { database: DatabaseStatus | null; advisory?: TemperatureAdvisory | null; replay?: ReplayStatus | null; role?: string; onReplayChanged?: () => void }) {
  const [active, setActive] = useState<Tab>('alerts')
  return <section className="space-y-5" aria-label="Alerts and history workspace">
    <div role="tablist" aria-label="History sections" className="history-tabs">{tabs.map(tab => <button key={tab.id} type="button" role="tab" id={`history-tab-${tab.id}`} aria-controls={`history-panel-${tab.id}`} aria-selected={active === tab.id} tabIndex={active === tab.id ? 0 : -1} onClick={() => setActive(tab.id)} onKeyDown={event => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
      event.preventDefault()
      const index = tabs.findIndex(item => item.id === active)
      const next = tabs[(index + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]
      setActive(next.id)
      document.getElementById(`history-tab-${next.id}`)?.focus()
    }}>{tab.title}</button>)}</div>
    <div role="tabpanel" id={`history-panel-${active}`} aria-labelledby={`history-tab-${active}`}>
      {active === 'alerts' && <NotificationHistory />}
      {active === 'sessions' && <PersistencePanel database={database} advisory={advisory} showNotifications={false} />}
      {active === 'comparison' && <Suspense fallback={<p className="loading-state">Loading historical analytics…</p>}><ComparativeAnalytics /></Suspense>}
      {active === 'replay' && <HistoricalReplay role={role} status={replay} changed={onReplayChanged} />}
    </div>
  </section>
}
