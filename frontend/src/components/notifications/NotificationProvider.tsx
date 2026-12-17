import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { API_BASE_URL, getLiveNotifications } from '../../services/api'
import type { LiveNotification } from '../../types/api'

type Preferences = { popups: boolean; sound: boolean; volume: number; recovery: boolean; connections: boolean; desktop: boolean }
const defaults: Preferences = { popups: true, sound: false, volume: 0.2, recovery: true, connections: true, desktop: false }
const readStored = <T,>(key: string, fallback: T): T => { try { return JSON.parse(localStorage.getItem(key) ?? '') as T } catch { return fallback } }
type Context = { events: LiveNotification[]; active: LiveNotification[]; interrupted: LiveNotification[]; unread: number; toasts: LiveNotification[];
  isRead: (id: string) => boolean;
  preferences: Preferences; permission: string; update: (patch: Partial<Preferences>) => void;
  acknowledge: (id: string) => void; markRead: (id: string) => void; markAllRead: () => void;
  dismiss: (id: string) => void; addTest: () => void; testSound: () => void; requestDesktop: () => Promise<void> }
const NotificationContext = createContext<Context | null>(null)
export const useNotifications = () => { const value = useContext(NotificationContext); if (!value) throw new Error('Notification provider missing'); return value }
export const useNotificationEvents = () => useContext(NotificationContext)?.events ?? []
export const useOptionalNotifications = () => useContext(NotificationContext)

function activeEvents(events: LiveNotification[]): LiveNotification[] {
  const active = new Map<string, LiveNotification>()
  for (const event of events) {
    const key = event.event_type.startsWith('TEMPERATURE_') ? `${event.session_id}:temperature` :
      event.event_type.startsWith('VIBRATION_') ? `${event.session_id}:vibration:${event.related_event_id}` :
      event.event_type.startsWith('SENSOR_') ? 'sensor' : null
    if (!key) continue
    if (['TEMPERATURE_WARNING', 'VIBRATION_ANOMALY_CONFIRMED', 'SENSOR_DISCONNECTED'].includes(event.event_type)) active.set(key, event)
    if (['TEMPERATURE_INTERRUPTED', 'VIBRATION_ANOMALY_INTERRUPTED'].includes(event.event_type)) active.set(key, event)
    if (['TEMPERATURE_RESOLVED', 'VIBRATION_ANOMALY_RESOLVED', 'SENSOR_RECONNECTED'].includes(event.event_type)) active.delete(key)
  }
  return [...active.values()]
}

export function NotificationProvider({ children, sessionId, userId }: { children: ReactNode; sessionId: string | null; userId?: string }) {
  const key = (suffix: string) => `edgegraph.notifications.${suffix}${userId ? `.${userId}` : ''}`
  const [events, setEvents] = useState<LiveNotification[]>([])
  const [toasts, setToasts] = useState<LiveNotification[]>([])
  const [read, setRead] = useState<string[]>(() => readStored(key('read'), []))
  const [ack, setAck] = useState<string[]>(() => readStored(key('ack'), []))
  const [preferences, setPreferences] = useState<Preferences>(() => readStored(key('preferences'), defaults))
  const [permission, setPermission] = useState(() => typeof Notification === 'undefined' ? 'unsupported' : Notification.permission)
  const seen = useRef(new Set<string>())
  const cursor = useRef<string | undefined>(undefined)
  const initialized = useRef(false)
  const prefsRef = useRef(preferences)
  const sessionRef = useRef(sessionId)
  const audio = useRef<AudioContext | null>(null)
  useEffect(() => { prefsRef.current = preferences; localStorage.setItem(key('preferences'), JSON.stringify(preferences)) }, [preferences, userId])
  useEffect(() => { sessionRef.current = sessionId }, [sessionId])
  useEffect(() => { localStorage.setItem(key('read'), JSON.stringify(read)) }, [read, userId])
  useEffect(() => { localStorage.setItem(key('ack'), JSON.stringify(ack)) }, [ack, userId])
  const play = (frequency: number) => {
    try {
      const context = audio.current ?? new AudioContext()
      audio.current = context
      const oscillator = context.createOscillator(), gain = context.createGain()
      oscillator.type = 'sine'; oscillator.frequency.value = frequency
      gain.gain.value = Math.min(0.35, prefsRef.current.volume * 0.25)
      oscillator.connect(gain); gain.connect(context.destination)
      oscillator.start(); oscillator.stop(context.currentTime + 0.16)
    } catch { /* Audio remains optional. */ }
  }
  useEffect(() => {
    let stopped = false, socket: WebSocket | null = null
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined
    const receive = (event: LiveNotification, live: boolean) => {
      if (seen.current.has(event.event_id)) return
      seen.current.add(event.event_id); cursor.current = event.event_id
      if (sessionRef.current && event.session_id && event.session_id !== sessionRef.current) return
      const item = { ...event, historical: !live || event.historical }
      setEvents(previous => [...previous, item].slice(-300))
      if (!live || event.historical) return
      const prefs = prefsRef.current
      const recovery = event.severity === 'RECOVERY'
      const connection = event.event_type.startsWith('SENSOR_')
      if ((recovery && !prefs.recovery) || (connection && !prefs.connections)) return
      if (prefs.popups) setToasts(previous => [...previous, item].slice(-3))
      if (prefs.sound && ['TEMPERATURE_WARNING', 'VIBRATION_ANOMALY_CONFIRMED'].includes(event.event_type)) play(event.event_type === 'TEMPERATURE_WARNING' ? 660 : 440)
      if (prefs.desktop && typeof Notification !== 'undefined' && Notification.permission === 'granted' &&
          ['TEMPERATURE_WARNING', 'VIBRATION_ANOMALY_CONFIRMED'].includes(event.event_type)) new Notification(event.message, { body: `${event.machine_id} · ${event.source ?? 'unknown'}` })
    }
    const poll = async () => { try { const result = await getLiveNotifications(cursor.current); if (!stopped) {
      const live = initialized.current; result.events.forEach(event => receive(event, live));
      if (result.cursor && !result.events.length) cursor.current = result.cursor
      initialized.current = true
    } } catch { /* The WebSocket may still be connected. */ } }
    const connect = () => {
      if (stopped || typeof WebSocket === 'undefined') return
      const url = `${API_BASE_URL.replace(/^http/, 'ws')}/api/notifications/ws${cursor.current ? `?after=${encodeURIComponent(cursor.current)}` : ''}`
      socket = new WebSocket(url)
      socket.onmessage = message => { try { receive(JSON.parse(message.data) as LiveNotification, true) } catch { /* Ignore malformed frame. */ } }
      socket.onclose = () => { if (!stopped) reconnectTimer = setTimeout(connect, 3000) }
    }
    void poll().then(connect)
    const timer = setInterval(() => { void poll() }, 2000)
    return () => { stopped = true; clearInterval(timer); clearTimeout(reconnectTimer); socket?.close() }
  }, [])
  const update = (patch: Partial<Preferences>) => setPreferences(previous => ({ ...previous, ...patch }))
  const acknowledge = (id: string) => { setAck(previous => [...new Set([...previous, id])]); setRead(previous => [...new Set([...previous, id])]); setToasts(previous => previous.filter(item => item.event_id !== id)) }
  const markRead = (id: string) => setRead(previous => [...new Set([...previous, id])])
  const markAllRead = () => setRead(previous => [...new Set([...previous, ...events.map(item => item.event_id)])])
  const dismiss = (id: string) => setToasts(previous => previous.filter(item => item.event_id !== id))
  const addTest = () => { const item: LiveNotification = { event_id: `TEST-${Date.now()}`, event_type: 'TEST_NOTIFICATION', severity: 'INFO', machine_id: 'M01', occurred_at: new Date().toISOString(), session_id: null, source: null, message: 'TEST notification — no sensor event', measured_values: {}, threshold_c: null, provenance: 'TEST', status: 'RESOLVED', related_event_id: null, historical: false }; setEvents(previous => [...previous, item]); setToasts(previous => [...previous, item].slice(-3)) }
  const requestDesktop = async () => { if (typeof Notification === 'undefined') { setPermission('unsupported'); return }; const result = await Notification.requestPermission(); setPermission(result); update({ desktop: result === 'granted' }) }
  const current = activeEvents(events).filter(item => item.event_type === 'SENSOR_DISCONNECTED' ||
    sessionId != null && item.session_id === sessionId || sessionId == null && item.status === 'INTERRUPTED')
  return <NotificationContext.Provider value={{ events, active: current.filter(item => item.status === 'ACTIVE'),
    interrupted: current.filter(item => item.status === 'INTERRUPTED'),
    unread: events.filter(item => !item.historical && !read.includes(item.event_id)).length, toasts, preferences, permission,
    update, isRead: id => read.includes(id), acknowledge, markRead, markAllRead, dismiss, addTest, testSound: () => play(660), requestDesktop }}>{children}</NotificationContext.Provider>
}
