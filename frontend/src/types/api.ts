export interface HealthResponse {
  status: 'ok'
  service: 'EdgeGraph-PM'
  version: string
}

export type Scenario = 'NORMAL' | 'ABNORMAL_VIBRATION' | 'ELEVATED_TEMPERATURE'
export type DataSource = 'SIMULATED' | 'REPLAYED' | 'LIVE_HARDWARE'
export type Freshness = 'NO_DATA' | 'FRESH' | 'STALE'
export type AcquisitionStatus = 'RUNNING' | 'STOPPED' | 'ERROR'

interface SensorBase {
  record_id: string
  version: 1
  machine_id: 'M01'
  session_id: string
  source: DataSource
  ts_ms: number
  host_received_at: string
  scenario: Scenario | null
}

export interface VibrationRecord extends SensorBase {
  type: 'vibration'
  ax_g: number
  ay_g: number
  az_g: number
}

export interface TemperatureRecord extends SensorBase {
  type: 'temperature'
  temp_c: number
}

export interface SimulationStatus {
  running: boolean
  scenario: Scenario
  session_id: string | null
  selected_source: DataSource | null
  vibration_target_hz: number
  temperature_target_hz: number
  error: string | null
}

export interface SystemStatus {
  api_status: 'ok'
  selected_source: DataSource | null
  active_data_source: DataSource | null
  acquisition_status: AcquisitionStatus
  simulation_status: AcquisitionStatus
  scenario: Scenario
  session_id: string | null
  hardware_status: 'NOT_IMPLEMENTED'
  machine_condition: 'NOT_EVALUATED'
  processing_status?: ProcessingState
  accepted_count: number
  rejected_count: number
  latest_vibration_at: string | null
  latest_temperature_at: string | null
  vibration_freshness: Freshness
  temperature_freshness: Freshness
  error: string | null
}

export type ProcessingState = 'NOT_RUNNING' | 'WAITING_FOR_DATA' | 'READY' | 'INVALID_SAMPLING' | 'INVALID_DATA' | 'SCENARIO_TRANSITION' | 'STALE' | 'ERROR'

export interface SamplingQuality {
  status: 'UNAVAILABLE' | 'UNIFORM' | 'RESAMPLED' | 'INVALID'
  target_rate_hz: number
  effective_rate_hz: number | null
  fft_rate_hz: number | null
  sample_count: number
  observed_duration_s: number | null
  median_interval_ms: number | null
  min_interval_ms: number | null
  max_interval_ms: number | null
  interval_std_ms: number | null
  relative_jitter: number | null
  largest_gap_ms: number | null
  resampled: boolean
  warnings: string[]
}

export interface AxisFeatures {
  mean_g: number
  std_g: number
  raw_rms_g: number
  dynamic_rms_g: number
  peak_to_peak_g: number
  max_abs_dynamic_g: number
  dominant_frequency_hz: number | null
}

export interface FeatureWindow {
  feature_schema_version: 1
  window_id: string
  machine_id: 'M01'
  session_id: string
  source: DataSource
  scenario: Scenario | null
  start_ts_ms: number
  end_ts_ms: number
  processed_at: string
  status: ProcessingState
  historical: boolean
  quality: SamplingQuality
  x: AxisFeatures | null
  y: AxisFeatures | null
  z: AxisFeatures | null
  combined_dynamic_rms_g: number | null
  temperature_c: number | null
  temperature_freshness: Freshness
  temperature_trend_c_per_min: number | null
  model_feature_columns: string[]
  model_feature_values: (number | null)[] | null
  feature_ready: boolean
  reason: string | null
}

export interface FeatureLatest {
  state: ProcessingState
  historical: boolean
  window: FeatureWindow | null
  reason: string | null
}

export interface ProcessingStatus {
  implemented: true
  state: ProcessingState
  machine_id: string | null
  session_id: string | null
  source: DataSource | null
  window_seconds: number
  update_interval_seconds: number
  min_samples: number
  last_processed_at: string | null
  last_ready_window_id: string | null
  quality: SamplingQuality | null
  reason: string | null
}

export interface FFTResult {
  window_id: string
  machine_id: string
  session_id: string
  source: DataSource
  scenario: Scenario | null
  processed_at: string
  status: ProcessingState
  historical: boolean
  effective_rate_hz: number
  fft_rate_hz: number
  frequency_resolution_hz: number
  nyquist_hz: number
  resampled: boolean
  frequency_hz: number[]
  amplitude_x_g: number[]
  amplitude_y_g: number[]
  amplitude_z_g: number[]
  dominant_frequency_x_hz: number | null
  dominant_frequency_y_hz: number | null
  dominant_frequency_z_hz: number | null
}

export interface FFTLatest {
  state: ProcessingState
  historical: boolean
  spectrum: FFTResult | null
  reason: string | null
}

export interface SensorHistory<T> {
  machine_id: 'M01'
  session_id: string | null
  source: DataSource | null
  record_type: 'vibration' | 'temperature'
  limit: number
  records: T[]
}

export interface LatestResponse {
  machine_id: 'M01'
  session_id: string | null
  source: DataSource | null
  vibration: VibrationRecord | null
  temperature: TemperatureRecord | null
  acquisition_status: AcquisitionStatus
  vibration_freshness: Freshness
  temperature_freshness: Freshness
  scenario: Scenario | null
  machine_condition: 'NOT_EVALUATED'
}
