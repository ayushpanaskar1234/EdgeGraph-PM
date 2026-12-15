import { useState, type ReactNode } from 'react'
import type { DatabaseStatus, ModelStatus, SystemStatus } from '../../types/api'
import { NotificationBanner, NotificationBell, NotificationToasts } from '../notifications/NotificationUi'

export const pages = [
  { path: '/', title: 'Overview', icon: '◫' },
  { path: '/monitoring', title: 'Live Monitoring', icon: '◉' },
  { path: '/signal-analysis', title: 'Signal Analysis', icon: '〰' },
  { path: '/diagnostics', title: 'AI Diagnostics', icon: '◇' },
  { path: '/network', title: 'Machine Network', icon: '⌘' },
  { path: '/history', title: 'Alerts & History', icon: '▤' },
  { path: '/settings', title: 'System Settings', icon: '⚙' },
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
    className={`nav-link ${page === item.path ? 'nav-link-active' : ''}`} title={item.title}><span aria-hidden="true" className="nav-icon">{item.icon}</span><span className="nav-text">{item.title}</span></a>)
  return <div className={`app-frame ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
    <a className="skip-link" href="#main-content">Skip to main content</a>
    <aside className="sidebar" aria-label="Application sidebar">
      <div className="brand"><span className="brand-mark" aria-hidden="true">E</span><div><strong>EdgeGraph-PM</strong><small>Academic Monitoring Prototype</small></div></div>
      <button type="button" className="sidebar-toggle" aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!sidebarCollapsed} onClick={toggleSidebar}>{sidebarCollapsed ? '»' : '«'} <span>{sidebarCollapsed ? 'Expand' : 'Collapse'} sidebar</span></button>
      <p className="nav-caption">WORKSPACE</p><nav aria-label="Primary navigation">{links}</nav>
      <div className="sidebar-status"><span className={`status-dot ${connection === 'connected' ? 'dot-good' : 'dot-bad'}`} /> API {status}<small>Local academic prototype</small></div>
    </aside>
    <div className="app-content">
      <header className="topbar"><div className="topbar-title"><button className="mobile-menu-button" type="button" aria-expanded={menuOpen} aria-controls="mobile-nav" aria-label="Toggle navigation" onClick={() => setMenuOpen(open => !open)}>☰</button><div><p className="eyebrow">M01 / MACHINE INTELLIGENCE</p><h1>{title}</h1></div></div>
      <div className="topbar-status" role="status" aria-live="polite">{authUser && <span className="status-pill" title={authUser.email}>{authUser.full_name} · {authUser.role}</span>}{onLogout && <button type="button" onClick={onLogout} className="btn-secondary">Logout</button>}<NotificationBell navigate={navigate} /><span className={`status-pill ${connection === 'connected' ? 'pill-good' : 'pill-neutral'}`}>API {status}</span><span className="status-pill">{system?.active_data_source === 'SIMULATED' ? 'SIMULATED DATA' : system?.active_data_source === 'LIVE_HARDWARE' ? 'LIVE HARDWARE DATA' : 'No active source'}</span><span className="status-pill">Acquisition {system?.acquisition_status ?? 'Unavailable'}</span><span className="status-pill status-secondary">Model {model?.state ?? 'Unavailable'}</span>{system?.active_data_source === 'LIVE_HARDWARE' && <span className="status-pill status-secondary">Physical model uncalibrated</span>}<span className="status-pill status-secondary">DB {database?.state ?? 'Unavailable'}</span></div>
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
