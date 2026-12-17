export interface HealthResponse {
  status: 'ok'
  service: 'EdgeGraph-PM'
  version: string
}

export type Scenario = 'NORMAL' | 'ABNORMAL_VIBRATION' | 'ELEVATED_TEMPERATURE'
export type DataSource = 'SIMULATED' | 'REPLAYED' | 'LIVE_HARDWARE'
export type Freshness = 'NO_DATA' | 'FRESH' | 'STALE'
export type AcquisitionStatus = 'RUNNING' | 'STOPPED' | 'ERROR'
export type HardwareConnectionState = 'DISCONNECTED' | 'CONNECTING' | 'WAITING_FOR_DEVICE' | 'WAITING_FOR_DATA' | 'RECEIVING_DATA' | 'DEGRADED' | 'STALE' | 'ERROR'

export interface SerialPortInfo { port: string; description: string | null; manufacturer: string | null; vid: number | null; pid: number | null }
export interface SerialPortList { ports: SerialPortInfo[] }
export interface HardwareStatus {
  implemented: true; connection_state: HardwareConnectionState; port: string | null; baud_rate: number | null
  device_identified: boolean; firmware_version: string | null; boot_id: string | null
  adxl345_initialized: boolean | null; temperature_sensor_type: 'DS18B20' | 'NTC_THERMISTOR' | null
  temperature_sensor_initialized: boolean | null; ds18b20_initialized: boolean | null; session_id: string | null
  vibration_target_hz: number | null; temperature_target_hz: number | null
  vibration_freshness: Freshness; temperature_freshness: Freshness
  latest_vibration_at: string | null; latest_temperature_at: string | null
  accepted_messages: number; rejected_messages: number; protocol_rejection_counts: Record<string, number>
  accepted_readings: number; rejected_readings: number; pre_identification_rejections: number; startup_sync_discards: number; startup_boot_messages: number
  protocol_error: string | null; error: string | null
}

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

export interface TemperatureAdvisory {
  state: 'NOT_EVALUATED' | 'BELOW_THRESHOLD' | 'WARNING' | 'STALE' | 'NOT_CONFIGURED' | 'ERROR'
  machine_id: 'M01'
  session_id: string | null
  source: DataSource | null
  latest_temperature_c: number | null
  warning_threshold_c: number | null
  clear_threshold_c: number | null
  configuration_provenance: string | null
  evaluated_at: string | null
  suggested_inspection: string | null
  reason: string | null
}

export interface LiveNotification {
  event_id: string; event_type: string; severity: 'INFO' | 'WARNING' | 'CRITICAL' | 'RECOVERY'
  machine_id: string; occurred_at: string; session_id: string | null; source: DataSource | null
  message: string; measured_values: Record<string, unknown>; threshold_c: number | null
  provenance: string | null; status: 'ACTIVE' | 'RESOLVED' | 'INTERRUPTED'; related_event_id: string | null; historical: boolean
}

export interface SystemStatus {
  api_status: 'ok'
  selected_source: DataSource | null
  active_data_source: DataSource | null
  acquisition_status: AcquisitionStatus
  simulation_status: AcquisitionStatus
  scenario: Scenario
  session_id: string | null
  hardware_status: HardwareConnectionState | 'NOT_IMPLEMENTED'
  machine_condition: 'NOT_EVALUATED' | 'NORMAL' | 'ANOMALY' | 'STALE' | 'MODEL_UNAVAILABLE'
  processing_status?: ProcessingState
  model_status?: ModelState
  anomaly_status?: EvaluationState
  graph_status?: 'UNAVAILABLE' | 'NO_ACTIVE_IMPACT' | 'PENDING_CONFIRMATION' | 'ACTIVE'
  accepted_count: number
  rejected_count: number
  latest_vibration_at: string | null
  latest_temperature_at: string | null
  vibration_freshness: Freshness
  temperature_freshness: Freshness
  error: string | null
  temperature_advisory?: TemperatureAdvisory | null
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
  attempted_windows?: number
  ready_windows?: number
  invalid_sampling_windows?: number
  insufficient_data_windows?: number
  feature_ready_windows?: number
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

export type ModelState = 'NOT_TRAINED' | 'READY' | 'INCOMPATIBLE' | 'LOAD_ERROR'
export type EvaluationState = 'NOT_EVALUATED' | 'WAITING_FOR_DATA' | 'MODEL_UNAVAILABLE' | 'INVALID_FEATURES' | 'STALE' | 'INCOMPATIBLE_SOURCE' | 'ERROR' | 'READY'

export interface ModelStatus {
  state: ModelState
  available: boolean
  reason: string | null
  model_id: string | null
  model_version: string | null
  algorithm: string | null
  trained_at: string | null
  training_provenance: string | null
  applicability: string | null
  feature_count: number | null
  feature_schema_version: number | null
  training_window_count: number | null
}

export interface PhysicalModelStatus {
  state: ModelState; available: boolean; reason: string | null; model_id: string | null
  model_version: string | null; applicability: 'LIVE_HARDWARE'; feature_count: 9
  feature_names: string[]; training_windows: number | null; evaluation_windows: number | null
  live_inference_enabled: boolean; live_inference_reason: string | null
  hardware_verification_status?: 'UNVERIFIED' | 'USER_CONFIRMED'; verification_checked_at?: string | null
}
export interface ModelSelection {
  source: DataSource | null; active_model: ModelStatus | PhysicalModelStatus | null
  synthetic_model: ModelStatus; experimental_physical_model: PhysicalModelStatus
  operating_state: string; current_inference_eligible: boolean; reason: string | null
}
export interface HistoricalPhysicalAssessment {
  provenance: 'EXPERIMENTAL_PHYSICAL_VIBRATION'; assessment_kind: 'HISTORICAL_OFFLINE'
  source: 'LIVE_HARDWARE'; session_id: string; model_version: string; current_inference: false
  feature_count: 9; operating_state: 'STEADY_RUNNING'; evaluated_windows: number
  normal_predictions: number; anomaly_predictions: number
  decision_score: { min: number; max: number; mean: number; median: number }
  results: { window_id: string; classification: 'NORMAL' | 'ANOMALY'; decision_score: number; event_status: string; historical: true }[]
  confirmed_events: number; resolved_events: number
  historical_impact: { availability: string; affected: { machine_id: string; dependency_impact_index: number }[]; limitation: string }
  limitations: string[]
}

export interface FeatureReference { median: number; q05: number; q25: number; q75: number; q95: number }
export interface ScenarioEvaluation { scenario: string; evaluated: number; normal_predictions: number; anomaly_predictions: number; median_score: number | null; min_score: number | null; max_score: number | null }
export interface ModelMetadata { model_id: string; model_version: string; trained_at: string; training_provenance: string; applicability: string; feature_schema_version: number; feature_names: string[]; feature_count: number; training_window_count: number; evaluation: ScenarioEvaluation[]; reference: Record<string, FeatureReference> }
export interface ModelMetadataResponse { state: ModelState; reason: string | null; metadata: ModelMetadata | null }
export interface FeatureDeviation { feature: string; observed: number; reference_median: number; reference_q05: number; reference_q95: number; direction: 'ABOVE' | 'BELOW' }
export interface AnomalyResult {
  window_id: string; machine_id: string; session_id: string; source: DataSource; feature_schema_version: number
  inferred_at: string; model_id: string; model_version: string; raw_prediction: 1 | -1
  model_provenance?: string | null
  classification: 'NORMAL' | 'ANOMALY'; decision_function_score: number; decision_boundary: number
  feature_ready: boolean; historical: boolean; deviations: FeatureDeviation[]
  suggested_inspection: string | null; event_status: 'NONE' | 'PENDING' | 'CONFIRMED' | 'CONTINUING' | 'RESOLVED'; event_id: string | null
}
export interface AnomalyLatest { state: EvaluationState; machine_condition: 'NORMAL' | 'ANOMALY' | 'NOT_EVALUATED' | 'STALE' | 'MODEL_UNAVAILABLE'; historical: boolean; result: AnomalyResult | null; reason: string | null }
export interface AnomalyHistory { machine_id: 'M01'; session_id: string | null; limit: number; results: AnomalyResult[] }
export interface AnomalyEvent { event_id: string; machine_id: string; session_id: string; source: DataSource; first_detected_at: string; confirmed_at: string; last_updated_at: string; resolved_at: string | null; model_id: string; model_version: string; model_provenance?: string | null; status: 'ACTIVE' | 'RESOLVED' | 'ENDED'; resolution_reason: string | null; latest_score: number; observed_issues: string[]; suggested_inspection: string }
export interface AlertsResponse { limit: number; events: AnomalyEvent[] }

export interface GraphMachine {
  machine_id: string; name: string; category: string; machine_type: 'PHYSICAL' | 'VIRTUAL'
  monitoring_capability: 'SENSOR_MONITORED' | 'NOT_MONITORED'; actual_condition: string
  dependency_impact_state: 'UNAVAILABLE' | 'NO_ACTIVE_IMPACT' | 'PENDING_CONFIRMATION' | 'ANOMALY_SOURCE' | 'POTENTIALLY_AFFECTED'
  dependency_impact_index: number | null; strongest_path: string[] | null
  source: DataSource | null; session_id: string | null
}
export interface GraphEdge { source: string; target: string; weight: number }
export interface GraphMachineDetail extends GraphMachine { direct_upstream: string[]; direct_downstream: string[]; upstream: string[]; reachable_downstream: string[] }
export interface ImpactEntry { machine_id: string; dependency_impact_index: number; strongest_path: string[]; dependency_depth: number; relationship: 'SOURCE' | 'DIRECT' | 'INDIRECT' }
export interface GraphImpact { availability: 'UNAVAILABLE' | 'NO_ACTIVE_IMPACT' | 'PENDING_CONFIRMATION' | 'ACTIVE'; reason: string | null; source_machine_id: string | null; machine_condition: string; event_id: string | null; event_status: string | null; source: DataSource | null; session_id: string | null; evaluated_at: string; historical: boolean; affected: ImpactEntry[]; limitation: string }
export interface GraphSnapshot { graph_id: string; graph_version: string; nodes: GraphMachine[]; edges: GraphEdge[]; impact: GraphImpact; evaluated_at: string; historical: boolean; assumption: string }
export interface GraphTraversal { start_machine_id: string; algorithm: 'BFS' | 'DFS'; ordered: string[]; tree_edges: GraphEdge[]; reachable_downstream: string[]; shortest_distances: Record<string, number> }

export interface DatabaseStatus { state: 'AVAILABLE' | 'DEGRADED' | 'UNAVAILABLE'; available: boolean; initialized: boolean; schema_version: number | null; writer_running: boolean; pending_operations: number; persisted_sensor_records: number; persisted_operations: number; failed_operations: number; dropped_records: number; write_batches: number; maximum_queue_depth: number; last_successful_write: string | null; last_error: string | null }
export interface SessionSummary { session_id: string; machine_id: string; source: DataSource; started_at: string; ended_at: string | null; status: 'RUNNING' | 'STOPPED' | 'INTERRUPTED' | 'ERROR'; initial_scenario: Scenario | null; termination_reason: string | null }
export interface SessionDetail extends SessionSummary { vibration_count: number; temperature_count: number; feature_count: number; inference_count: number; event_count: number; historical: true }
export interface SessionPage { limit: number; offset: number; total: number; sessions: SessionSummary[] }
export interface StoredReadingPage<T> { session_id: string; source: DataSource; historical: true; record_type: 'vibration' | 'temperature'; limit: number; offset: number; total: number; records: T[] }
export interface StoredFeaturePage { session_id: string; source: DataSource; historical: true; limit: number; offset: number; total: number; windows: FeatureWindow[] }
export interface StoredInferencePage { session_id: string; source: DataSource; historical: true; limit: number; offset: number; total: number; results: AnomalyResult[] }
export interface StoredAlertPage { limit: number; offset: number; total: number; historical: true; events: AnomalyEvent[] }
export interface StoredImpact { snapshot_id: string; event_id: string; session_id: string; source_machine_id: string; source: DataSource; graph_version: string; evaluated_at: string; impact_state: string; payload: { affected: ImpactEntry[]; reason: string | null; historical: boolean }; historical: true }
export interface StoredImpactHistory { event_id: string; historical: true; snapshots: StoredImpact[] }

export type OperatingStateFilter = 'ALL' | 'MOTOR_OFF' | 'STARTUP' | 'STEADY_RUNNING' | 'SHUTDOWN' | 'MANUAL_TEST' | 'UNKNOWN'
export interface HistoricalStats { count: number; min: number | null; max: number | null; mean: number | null; median: number | null; std_dev: number | null; unit?: string }
export interface ComparisonSession {
  session_id: string; machine_id: string; source: DataSource; started_at: string; ended_at: string | null; duration_s: number | null; status: string
  vibration_count: number; temperature_count: number; effective_sampling_hz: number | null
  valid_windows: number; invalid_windows: number; transition_crossing_windows: number; feature_schemas: number[]
  annotations: { state: string; effective_ts_ms: number; annotated_at_utc: string }[]; annotations_missing: boolean
  calibration_status: string | null; temperature_sensor: string | null; sensor_config: Record<string, unknown> | null; mounting_description: string | null
  temperature: { statistics: HistoricalStats; series: { relative_s: number; temperature_c: number }[]; downsampled: boolean; sample_stride: number; warning_count: number | null; recovery_count: number | null; interrupted_count: number | null; measured_warning_duration_s: number | null }
  features: Record<string, HistoricalStats>
  inference: { availability: string; normal_count: number; anomaly_count: number; offline_count: number; models: { model_id: string; model_version: string; feature_contract: string; provenance: string }[]; decision_scores: HistoricalStats | null }
  alerts: { available_for_state_filter: boolean; confirmed_anomalies: number | null; measured_recoveries: number | null; interrupted_anomalies: number | null; sensor_disconnections: number | null; acknowledged: number | null; impact_snapshot_count: number | null; affected: { machine_id: string; max_impact_index: number }[] }
}
export interface HistoricalComparison { baseline_id: string; operating_state: OperatingStateFilter; sessions: ComparisonSession[]; compatibility: { temperature: boolean; vibration: boolean; scores: boolean }; compatibility_by_session: Record<string, { temperature: boolean; vibration: boolean; scores: boolean }>; warnings: string[]; limitations: string[]; deltas: Record<string, Record<string, { absolute: number | null; percent: number | null }>> }
