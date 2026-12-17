import type { AlertsResponse, AnomalyHistory, AnomalyLatest, DatabaseStatus, FFTLatest, FeatureLatest, GraphMachineDetail, GraphSnapshot, GraphTraversal, HardwareStatus, HealthResponse, LatestResponse, LiveNotification, ModelMetadataResponse, ModelStatus, ModelSelection, HistoricalPhysicalAssessment, HistoricalComparison, OperatingStateFilter, ProcessingStatus, Scenario, SensorHistory, SerialPortList, SessionDetail, SessionPage, SimulationStatus, StoredAlertPage, StoredFeaturePage, StoredImpactHistory, StoredInferencePage, StoredReadingPage, SystemStatus, TemperatureRecord, VibrationRecord, DataSource } from '../types/api'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
export const csrfToken = () => typeof document === 'undefined' ? '' : document.cookie.split('; ').find(item => item.startsWith('edgegraph_csrf='))?.split('=')[1] ?? ''

export async function getHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/health`, { cache: 'no-store' })
  if (!response.ok) throw new Error(`Backend returned HTTP ${response.status}.`)

  const data: unknown = await response.json()
  if (
    typeof data !== 'object' || data === null ||
    !('status' in data) || data.status !== 'ok' ||
    !('service' in data) || data.service !== 'EdgeGraph-PM' ||
    !('version' in data) || typeof data.version !== 'string'
  ) {
    throw new Error('Backend returned an unexpected health response.')
  }
  return data as HealthResponse
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    cache: 'no-store',
    credentials: 'include',
    ...init,
    headers: { ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...(init?.method && init.method !== 'GET' ? { 'X-CSRF-Token': csrfToken() } : {}), ...init?.headers },
  })
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('edgegraph:session-expired'))
    let detail = `Backend returned HTTP ${response.status}.`
    try {
      const body = await response.json() as { detail?: string | { loc?: (string | number)[]; msg?: string }[] }
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) detail = body.detail.map(item => `${item.loc?.filter(part => part !== 'body').join('.') || 'Request'}: ${item.msg ?? 'Invalid value'}`).join('; ') || detail
    } catch { /* Preserve the HTTP error if the body is not JSON. */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export const getSystemStatus = () => apiRequest<SystemStatus>('/api/system/status')
export const changeAdminPassword = (current_password: string, new_password: string) => apiRequest<unknown>('/api/auth/admin/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) })
export interface ReplayStatus {
  source: 'REPLAYED' | null; original_session_id: string | null; playback_id: string | null
  original_source: DataSource | null; state: 'STOPPED' | 'READY' | 'PLAYING' | 'PAUSED' | 'ENDED' | 'ERROR'
  reason: string | null; speed: number; position_ms: number; elapsed_ms: number; duration_ms: number
  recorded_operating_state: string; delivered_readings: number; analysis_state: string
  feature: FeatureLatest['window']; fft: FFTLatest['spectrum']
  assessment: { state: string; reason?: string | null; classification?: string; decision_score?: number; model_id?: string; confirmed?: boolean } | null
  impact: { machine_id: string; dependency_impact_index: number; strongest_path: string[] }[]
  vibration: VibrationRecord[]; temperature: TemperatureRecord[]
}
export interface ReplayDetail {
  session_id: string; original_source: DataSource; machine_id: string; started_at: string; ended_at: string | null
  duration_ms: number; first_ts_ms: number; last_ts_ms: number; vibration_count: number; temperature_count: number
  sampling_configuration: Record<string, unknown>; calibration_status: string; temperature_sensor: string | null
  candidate_normal: boolean | null; model: string; annotations: { state: string; effective_ts_ms: number; note: string | null }[]
}
export const getReplayStatus = () => apiRequest<ReplayStatus>('/api/replay/status')
export const getReplaySessions = (query = '') => apiRequest<{ sessions: { session_id: string; source: string; started_at: string }[] }>(`/api/replay/sessions?q=${encodeURIComponent(query)}`)
export const getReplayDetail = (id: string) => apiRequest<ReplayDetail>(`/api/replay/sessions/${encodeURIComponent(id)}`)
export const selectReplay = (session_id: string) => apiRequest<ReplayStatus>('/api/replay/select', { method: 'POST', body: JSON.stringify({ session_id }) })
export const commandReplay = (action: string, position_ms?: number, speed?: number) => apiRequest<ReplayStatus>('/api/replay/command', { method: 'POST', body: JSON.stringify({ action, position_ms, speed }) })
export const getLiveNotifications = (after?: string) => apiRequest<{ events: LiveNotification[]; cursor: string | null }>(`/api/notifications/live${after ? `?after=${encodeURIComponent(after)}` : ''}`)
export const getNotificationHistory = (params: URLSearchParams) => apiRequest<{ total: number; events: LiveNotification[] }>(`/api/notifications/history?${params}`)
export interface PhysicalTemperatureConfig { enabled: boolean; warning_threshold_c: number | null; clear_threshold_c: number | null; provenance: string }
export const getPhysicalTemperatureConfig = () => apiRequest<PhysicalTemperatureConfig>('/api/system/physical-temperature-advisory')
export const setPhysicalTemperatureConfig = (warning_threshold_c: number, clear_threshold_c: number, enabled: boolean) => apiRequest<PhysicalTemperatureConfig>('/api/system/physical-temperature-advisory', { method: 'POST', body: JSON.stringify({ warning_threshold_c, clear_threshold_c, enabled }) })
export const getLatest = () => apiRequest<LatestResponse>('/api/machines/M01/latest')
export const getSimulationStatus = () => apiRequest<SimulationStatus>('/api/simulation/status')
export const getHardwarePorts = () => apiRequest<SerialPortList>('/api/hardware/ports')
export const getHardwareStatus = () => apiRequest<HardwareStatus>('/api/hardware/status')
export const connectHardware = (port: string, baud_rate: number) => apiRequest<HardwareStatus>('/api/hardware/connect', { method: 'POST', body: JSON.stringify({ port, baud_rate }) })
export const disconnectHardware = () => apiRequest<HardwareStatus>('/api/hardware/disconnect', { method: 'POST' })
export interface PhysicalCollection {
  source: 'LIVE_HARDWARE'
  session_id: string | null
  saved_session: boolean
  has_metadata: boolean
  connection_state: string
  current_state: string
  duration_seconds: number
  vibration_count: number
  temperature_count: number
  ready_features: number
  invalid_features: number
  eligible_training_windows: number
  effective_rate_hz: number | null
  calibration_status: string
  candidate_normal: boolean
  annotations: { state: string; effective_ts_ms: number; annotated_at_utc: string; note: string | null }[]
  reference_count: number
  progress: string
}
export const getPhysicalCollection = (sessionId?: string) => apiRequest<PhysicalCollection>(`/api/physical/collection${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ''}`)
export const annotatePhysicalState = (session_id: string, state: string) => apiRequest<unknown>('/api/physical/annotations', { method: 'POST', body: JSON.stringify({ session_id, state }) })
export const confirmPhysicalCandidate = (session_id: string, confirmation: string, mounting_description: string) => apiRequest<unknown>('/api/physical/candidate', { method: 'POST', body: JSON.stringify({ session_id, confirm_normal_operation: true, confirmation, mounting_description }) })
export const startSimulation = (scenario: Scenario) => apiRequest<SimulationStatus>('/api/simulation/start', { method: 'POST', body: JSON.stringify({ scenario }) })
export const stopSimulation = () => apiRequest<SimulationStatus>('/api/simulation/stop', { method: 'POST' })
export const changeScenario = (scenario: Scenario) => apiRequest<SimulationStatus>('/api/simulation/scenario', { method: 'POST', body: JSON.stringify({ scenario }) })
export const getProcessingStatus = () => apiRequest<ProcessingStatus>('/api/processing/status')
export const getLatestFeatures = () => apiRequest<FeatureLatest>('/api/machines/M01/features/latest')
export const getLatestFFT = () => apiRequest<FFTLatest>('/api/machines/M01/fft/latest')
export const getVibrationHistory = () => apiRequest<SensorHistory<VibrationRecord>>('/api/machines/M01/history?type=vibration&limit=200')
export const getTemperatureHistory = () => apiRequest<SensorHistory<TemperatureRecord>>('/api/machines/M01/history?type=temperature&limit=60')
export const getModelStatus = () => apiRequest<ModelStatus>('/api/model/status')
export const getModelSelection = () => apiRequest<ModelSelection>('/api/model/selection')
export interface HardwareVerificationInput {
  motor_rated_min_v: number; motor_rated_max_v: number; measured_supply_v: number
  motor_max_current_a: number; power_connection_type: 'DIRECT_BATTERY' | 'RATED_SWITCH' | 'MOTOR_DRIVER'
  switch_or_driver_rating_a?: number; battery_holder_checked?: boolean; battery_wiring_checked?: boolean
  battery_current_compatible?: boolean; electrical_protection_checked?: boolean; electrical_protection_description?: string
  current_evidence: string; measured_supply_instrument: string
  motor_securely_fixed: boolean; sensor_mounting_checked: boolean; wiring_insulated: boolean
  supply_independent_of_esp32_usb: boolean; user_confirms_checks: boolean
}
export const verifyPhysicalHardware = (body: HardwareVerificationInput) => apiRequest<unknown>('/api/model/physical/hardware-verification', { method: 'POST', body: JSON.stringify(body) })
export const setPhysicalExperimentalMode = (enabled: boolean) => apiRequest<unknown>('/api/model/physical/experimental-mode', { method: 'POST', body: JSON.stringify({ enabled }) })
export const getHistoricalPhysicalAssessment = () => apiRequest<HistoricalPhysicalAssessment>('/api/model/physical/historical-assessment')
export const getModelMetadata = () => apiRequest<ModelMetadataResponse>('/api/model/metadata')
export const getLatestAnomaly = () => apiRequest<AnomalyLatest>('/api/machines/M01/anomaly/latest')
export const getAnomalyHistory = () => apiRequest<AnomalyHistory>('/api/machines/M01/anomaly/history?limit=100')
export const getAlerts = () => apiRequest<AlertsResponse>('/api/alerts?limit=100')
export const getGraph = () => apiRequest<GraphSnapshot>('/api/graph')
export const getGraphMachine = (machineId: string) => apiRequest<GraphMachineDetail>(`/api/machines/${encodeURIComponent(machineId)}`)
export const getGraphTraversal = (start: string, algorithm: 'BFS' | 'DFS') => apiRequest<GraphTraversal>(`/api/graph/traversal?start_machine_id=${encodeURIComponent(start)}&algorithm=${algorithm}`)
export const getDatabaseStatus = () => apiRequest<DatabaseStatus>('/api/database/status')
export const getStoredSessions = (offset = 0, source?: DataSource | '', status?: string) => apiRequest<SessionPage>(`/api/history/sessions?limit=20&offset=${offset}${source ? `&source=${source}` : ''}${status ? `&status=${status}` : ''}`)
export function comparisonPath(ids: string[], baseline: string, state: OperatingStateFilter, csv = false) {
  const params = new URLSearchParams({ baseline_id: baseline, operating_state: state })
  ids.forEach(id => params.append('session_id', id))
  return `/api/analytics/compare${csv ? '.csv' : ''}?${params}`
}
export const getHistoricalComparison = (ids: string[], baseline: string, state: OperatingStateFilter) =>
  apiRequest<HistoricalComparison>(comparisonPath(ids, baseline, state))
export const getStoredSession = (id: string) => apiRequest<SessionDetail>(`/api/history/sessions/${encodeURIComponent(id)}`)
export const getStoredReadings = <T>(id: string, type: 'vibration' | 'temperature', limit = 200, offset = 0) => apiRequest<StoredReadingPage<T>>(`/api/history/sessions/${encodeURIComponent(id)}/readings?record_type=${type}&limit=${limit}&offset=${offset}`)
export const getStoredFeatures = (id: string, offset = 0) => apiRequest<StoredFeaturePage>(`/api/history/sessions/${encodeURIComponent(id)}/features?limit=100&offset=${offset}`)
export const getStoredInferences = (id: string, offset = 0) => apiRequest<StoredInferencePage>(`/api/history/sessions/${encodeURIComponent(id)}/inferences?limit=100&offset=${offset}`)
export const getStoredAlerts = (offset = 0, sessionId?: string) => apiRequest<StoredAlertPage>(`/api/history/alerts?limit=20&offset=${offset}${sessionId ? `&session_id=${encodeURIComponent(sessionId)}` : ''}`)
export const getStoredImpact = (eventId: string) => apiRequest<StoredImpactHistory>(`/api/history/alerts/${encodeURIComponent(eventId)}/impact`)
