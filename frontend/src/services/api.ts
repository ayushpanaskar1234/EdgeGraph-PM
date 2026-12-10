import type { FFTLatest, FeatureLatest, HealthResponse, LatestResponse, ProcessingStatus, Scenario, SensorHistory, SimulationStatus, SystemStatus, TemperatureRecord, VibrationRecord } from '../types/api'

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
export const startSimulation = (scenario: Scenario) => apiRequest<SimulationStatus>('/api/simulation/start', { method: 'POST', body: JSON.stringify({ scenario }) })
export const stopSimulation = () => apiRequest<SimulationStatus>('/api/simulation/stop', { method: 'POST' })
export const changeScenario = (scenario: Scenario) => apiRequest<SimulationStatus>('/api/simulation/scenario', { method: 'POST', body: JSON.stringify({ scenario }) })
export const getProcessingStatus = () => apiRequest<ProcessingStatus>('/api/processing/status')
export const getLatestFeatures = () => apiRequest<FeatureLatest>('/api/machines/M01/features/latest')
export const getLatestFFT = () => apiRequest<FFTLatest>('/api/machines/M01/fft/latest')
export const getVibrationHistory = () => apiRequest<SensorHistory<VibrationRecord>>('/api/machines/M01/history?type=vibration&limit=200')
export const getTemperatureHistory = () => apiRequest<SensorHistory<TemperatureRecord>>('/api/machines/M01/history?type=temperature&limit=60')
