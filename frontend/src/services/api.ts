import type { AlertsResponse, AnomalyHistory, AnomalyLatest, DatabaseStatus, FFTLatest, FeatureLatest, GraphMachineDetail, GraphSnapshot, GraphTraversal, HardwareStatus, HealthResponse, LatestResponse, ModelMetadataResponse, ModelStatus, ProcessingStatus, Scenario, SensorHistory, SerialPortList, SessionDetail, SessionPage, SimulationStatus, StoredAlertPage, StoredFeaturePage, StoredImpactHistory, StoredInferencePage, StoredReadingPage, SystemStatus, TemperatureRecord, VibrationRecord, DataSource } from '../types/api'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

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
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...init.headers } : init?.headers,
  })
  if (!response.ok) {
    let detail = `Backend returned HTTP ${response.status}.`
    try {
      const body = await response.json() as { detail?: string }
      if (typeof body.detail === 'string') detail = body.detail
    } catch { /* Preserve the HTTP error if the body is not JSON. */ }
    throw new Error(detail)
  }
  return response.json() as Promise<T>
}

export const getSystemStatus = () => apiRequest<SystemStatus>('/api/system/status')
export const getLatest = () => apiRequest<LatestResponse>('/api/machines/M01/latest')
export const getSimulationStatus = () => apiRequest<SimulationStatus>('/api/simulation/status')
export const getHardwarePorts = () => apiRequest<SerialPortList>('/api/hardware/ports')
export const getHardwareStatus = () => apiRequest<HardwareStatus>('/api/hardware/status')
export const connectHardware = (port: string, baud_rate: number) => apiRequest<HardwareStatus>('/api/hardware/connect', { method: 'POST', body: JSON.stringify({ port, baud_rate }) })
export const disconnectHardware = () => apiRequest<HardwareStatus>('/api/hardware/disconnect', { method: 'POST' })
export const startSimulation = (scenario: Scenario) => apiRequest<SimulationStatus>('/api/simulation/start', { method: 'POST', body: JSON.stringify({ scenario }) })
export const stopSimulation = () => apiRequest<SimulationStatus>('/api/simulation/stop', { method: 'POST' })
export const changeScenario = (scenario: Scenario) => apiRequest<SimulationStatus>('/api/simulation/scenario', { method: 'POST', body: JSON.stringify({ scenario }) })
export const getProcessingStatus = () => apiRequest<ProcessingStatus>('/api/processing/status')
export const getLatestFeatures = () => apiRequest<FeatureLatest>('/api/machines/M01/features/latest')
export const getLatestFFT = () => apiRequest<FFTLatest>('/api/machines/M01/fft/latest')
export const getVibrationHistory = () => apiRequest<SensorHistory<VibrationRecord>>('/api/machines/M01/history?type=vibration&limit=200')
export const getTemperatureHistory = () => apiRequest<SensorHistory<TemperatureRecord>>('/api/machines/M01/history?type=temperature&limit=60')
export const getModelStatus = () => apiRequest<ModelStatus>('/api/model/status')
export const getModelMetadata = () => apiRequest<ModelMetadataResponse>('/api/model/metadata')
export const getLatestAnomaly = () => apiRequest<AnomalyLatest>('/api/machines/M01/anomaly/latest')
export const getAnomalyHistory = () => apiRequest<AnomalyHistory>('/api/machines/M01/anomaly/history?limit=100')
export const getAlerts = () => apiRequest<AlertsResponse>('/api/alerts?limit=100')
export const getGraph = () => apiRequest<GraphSnapshot>('/api/graph')
export const getGraphMachine = (machineId: string) => apiRequest<GraphMachineDetail>(`/api/machines/${encodeURIComponent(machineId)}`)
export const getGraphTraversal = (start: string, algorithm: 'BFS' | 'DFS') => apiRequest<GraphTraversal>(`/api/graph/traversal?start_machine_id=${encodeURIComponent(start)}&algorithm=${algorithm}`)
export const getDatabaseStatus = () => apiRequest<DatabaseStatus>('/api/database/status')
export const getStoredSessions = (offset = 0, source?: DataSource | '', status?: string) => apiRequest<SessionPage>(`/api/history/sessions?limit=20&offset=${offset}${source ? `&source=${source}` : ''}${status ? `&status=${status}` : ''}`)
export const getStoredSession = (id: string) => apiRequest<SessionDetail>(`/api/history/sessions/${encodeURIComponent(id)}`)
export const getStoredReadings = <T>(id: string, type: 'vibration' | 'temperature', limit = 200, offset = 0) => apiRequest<StoredReadingPage<T>>(`/api/history/sessions/${encodeURIComponent(id)}/readings?record_type=${type}&limit=${limit}&offset=${offset}`)
export const getStoredFeatures = (id: string, offset = 0) => apiRequest<StoredFeaturePage>(`/api/history/sessions/${encodeURIComponent(id)}/features?limit=100&offset=${offset}`)
export const getStoredInferences = (id: string, offset = 0) => apiRequest<StoredInferencePage>(`/api/history/sessions/${encodeURIComponent(id)}/inferences?limit=100&offset=${offset}`)
export const getStoredAlerts = (offset = 0, sessionId?: string) => apiRequest<StoredAlertPage>(`/api/history/alerts?limit=20&offset=${offset}${sessionId ? `&session_id=${encodeURIComponent(sessionId)}` : ''}`)
export const getStoredImpact = (eventId: string) => apiRequest<StoredImpactHistory>(`/api/history/alerts/${encodeURIComponent(eventId)}/impact`)
