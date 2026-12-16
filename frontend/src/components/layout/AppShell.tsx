import { useState, type ReactNode } from 'react'
import type { DatabaseStatus, ModelStatus, SystemStatus } from '../../types/api'
import { NotificationBanner, NotificationBell, NotificationToasts } from '../notifications/NotificationUi'
import './AppShell.css'

const iconPaths = {
  overview: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
  monitoring: <><path d="M2 12h4l3-7 5 14 3-7h5" /></>,
  signal: <><path d="M2 16c4 0 4-8 8-8s4 8 8 8 4-8 6-8" /></>,
  diagnostics: <><path d="m12 2 9 5v10l-9 5-9-5V7zM8 12l3 3 5-6" /></>,
  network: <><circle cx="4" cy="12" r="2" /><circle cx="19" cy="5" r="2" /><circle cx="19" cy="19" r="2" /><path d="m6 11 11-5M6 13l11 5" /></>,
  history: <><path d="M4 3h16v18H4zM8 8h8M8 12h8M8 16h5" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2" /></>,
}
function Icon({ name }: { name: keyof typeof iconPaths }) { return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{iconPaths[name]}</svg> }
function BrandMark() { return <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M7 35V13l17-9 17 9v22l-17 9z" /><path d="M15 24h18M24 15v18M15 24l9-9 9 9-9 9z" /></svg> }

export const pages = [
  { path: '/', title: 'Overview', icon: 'overview' },
  { path: '/monitoring', title: 'Live Monitoring', icon: 'monitoring' },
  { path: '/signal-analysis', title: 'Signal Analysis', icon: 'signal' },
  { path: '/diagnostics', title: 'AI Diagnostics', icon: 'diagnostics' },
  { path: '/network', title: 'Machine Network', icon: 'network' },
  { path: '/history', title: 'Alerts & History', icon: 'history' },
  { path: '/settings', title: 'System Settings', icon: 'settings' },
] as const

export type PagePath = (typeof pages)[number]['path']
export function pageForPath(path: string): PagePath { return pages.find(page => page.path === path)?.path ?? '/' }

interface Props {
  authUser?: { full_name: string; email: string; role: string }
  onLogout?: () => void
  page: PagePath
  navigate: (path: PagePath) => void
  connection: 'checking' | 'connected' | 'disconnected'
  system: SystemStatus | null
  model: ModelStatus | null
  database: DatabaseStatus | null
  version: string | null
  controls: ReactNode
  children: ReactNode
}

export default function AppShell({ page, navigate, connection, system, model, database, version, controls, children, authUser, onLogout }: Props) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('edgegraph.sidebar.collapsed') === 'true')
  const toggleSidebar = () => setSidebarCollapsed(value => { localStorage.setItem('edgegraph.sidebar.collapsed', String(!value)); return !value })
  const title = pages.find(item => item.path === page)?.title ?? 'Overview'
  const status = connection === 'connected' ? 'Connected' : connection === 'checking' ? 'Checking' : 'Disconnected'
  const links = pages.map(item => <a key={item.path} href={item.path} aria-label={item.title} aria-current={page === item.path ? 'page' : undefined}
    onClick={event => { event.preventDefault(); navigate(item.path); setMenuOpen(false) }}
    className={`nav-link ${page === item.path ? 'nav-link-active' : ''}`} title={item.title}><span className="nav-icon"><Icon name={item.icon} /></span><span className="nav-text">{item.title}</span></a>)
  return <div className={`app-frame ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
    <a className="skip-link" href="#main-content">Skip to main content</a>
    <aside className="sidebar" aria-label="Application sidebar">
      <div className="brand"><span className="brand-mark"><BrandMark /></span><div><strong>EdgeGraph-PM</strong><small>Academic Monitoring Prototype</small></div></div>
      <button type="button" className="sidebar-toggle" aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!sidebarCollapsed} onClick={toggleSidebar}>{sidebarCollapsed ? '»' : '«'} <span>{sidebarCollapsed ? 'Expand' : 'Collapse'} sidebar</span></button>
      <p className="nav-caption">WORKSPACE</p><nav aria-label="Primary navigation">{links}</nav>
      <div className="sidebar-status"><span className={`status-dot ${connection === 'connected' ? 'dot-good' : 'dot-bad'}`} /> API {status}<small>Local academic prototype</small></div>
    </aside>
    <div className="app-content">
      <header className="topbar"><div className="topbar-title"><button className="mobile-menu-button" type="button" aria-expanded={menuOpen} aria-controls="mobile-nav" aria-label="Toggle navigation" onClick={() => setMenuOpen(open => !open)}>☰</button><div><p className="eyebrow">M01 / MACHINE INTELLIGENCE</p><h1>{title}</h1></div></div>
      <div className="topbar-status"><span className="shell-source" role="status"><span>{system?.active_data_source === 'SIMULATED' ? 'SIMULATED DATA' : system?.active_data_source === 'LIVE_HARDWARE' ? 'LIVE HARDWARE DATA' : 'NO ACTIVE SOURCE'}</span> · {system?.acquisition_status ?? 'UNAVAILABLE'}</span><details className="shell-popover"><summary aria-label="System status"><span className={`status-dot ${connection === 'connected' ? 'dot-good' : 'dot-bad'}`} />System</summary><div className="shell-popover-content"><strong>System status</strong><dl><dt>API</dt><dd>{status}</dd><dt>Database</dt><dd>{database?.state ?? 'Unavailable'}</dd><dt>Model</dt><dd>{model?.state ?? 'Unavailable'}</dd><dt>Connectivity</dt><dd>{system?.hardware_status ?? 'Unavailable'}</dd>{system?.active_data_source === 'LIVE_HARDWARE' && <><dt>Physical model</dt><dd>Experimental · uncalibrated</dd></>}</dl></div></details><NotificationBell navigate={navigate} />{authUser && <details className="shell-popover shell-profile"><summary aria-label="Profile menu"><span className="shell-avatar">{authUser.full_name.trim().charAt(0).toUpperCase()}</span><span className="shell-profile-name">{authUser.full_name}</span><span className="shell-role">{authUser.role}</span></summary><div className="shell-popover-content"><strong>{authUser.full_name}</strong><p>{authUser.email || 'Administrator account'}</p><p>{authUser.role} access</p>{onLogout && <button type="button" className="btn-secondary" onClick={onLogout}>Sign out</button>}</div></details>}</div>
      </header>
      {menuOpen && <nav id="mobile-nav" className="mobile-nav" aria-label="Mobile navigation">{links}</nav>}
      <NotificationBanner navigate={navigate} />
      <NotificationToasts navigate={navigate} />
      <div className="control-wrap">{controls}</div>
      <main id="main-content" className="page-content" tabIndex={-1}>{children}</main>
      <footer className="app-footer">EdgeGraph-PM · API {version ?? 'unavailable'} · Local academic prototype · Synthetic results are not physical measurements</footer>
    </div>
  </div>
}
