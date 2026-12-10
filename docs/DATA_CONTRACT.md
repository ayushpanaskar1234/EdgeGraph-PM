# Data contract (sensor version 1; feature schema version 1)

All examples here are **illustrative synthetic data**, not physical measurements. JSON-lines requires exactly one JSON object per line. The ESP32 wire protocol remains proposed; no serial JSON-lines parser exists yet. TASK-003 implements a version-1 internal source-record schema and host normalization for simulation only. The internal source record already includes session, source, and scenario metadata; the ingestion service adds record ID and host receipt time.

## Identifiers and states
- Data sources: `SIMULATED`, `REPLAYED`, `LIVE_HARDWARE`. A source is mandatory on every normalized and derived record.
- Machine IDs: stable strings such as `M01`. Initial nodes: `M01` Physical Motor (`PHYSICAL`), `M02` Virtual Pump, `M03` Virtual Fan, `M04` Virtual Conveyor, `M05` Virtual Production Unit (all `VIRTUAL`).
- Session ID: host-generated unique identifier per source run/connection/replay. TASK-003 creates a UUID at each simulation start, retains it across scenario changes, and keeps at most eight sessions by default. Required on internal source and normalized records; may be supplied in an extended future wire message but is not trusted as the host session ID.
- Condition: `NORMAL`, `ANOMALOUS`, `UNKNOWN`, `INSUFFICIENT_DATA`, `STALE`, `UNAVAILABLE`. A separate `data_quality` or reason explains invalid/incomplete data. Only valid, fresh, compatible-model inference may yield `NORMAL`.
- Graph impact: `NONE`, `POTENTIAL`, or `UNKNOWN`, separate from observed condition. A virtual node marked `POTENTIAL` is not a measured fault.

## Wire JSON-lines messages
Required fields for both types: `version` (integer 1), `type`, `machine_id` (known nonempty ID), `ts_ms` (nonnegative device milliseconds within device counter range). Vibration requires finite numeric `ax_g`, `ay_g`, `az_g` in acceleration units of g. Temperature requires finite numeric `temp_c` in degrees Celsius. Optional `device_id` and `sequence` may aid restart/deduplication; unknown fields should be rejected or explicitly versioned, not silently reinterpreted. Vibration and temperature are independent messages and may arrive at different rates.

Illustrative vibration line:
```json
{"version":1,"type":"vibration","machine_id":"M01","ts_ms":123456,"ax_g":0.01,"ay_g":-0.02,"az_g":1.00}
```
Illustrative temperature line:
```json
{"version":1,"type":"temperature","machine_id":"M01","ts_ms":123500,"temp_c":27.5}
```

## Normalized records
TASK-003 actual internal source input: `version: 1`, `type: vibration|temperature`, `machine_id: M01`, `session_id`, `source`, `ts_ms` (nonnegative monotonic source milliseconds), optional `scenario` (required for `SIMULATED`, absent for other source identifiers), and the measurement fields. The common ingestion service validates it and adds `record_id` and `host_received_at` (UTC). The actual API record uses `type`, `version`, and `ts_ms`; the earlier proposed `message_type`, `protocol_version`, and `device_ts_ms` names are **not** separate fields in TASK-003 responses. `host_received_at` is assigned by the laptop. Do not use source milliseconds as wall-clock time. Invalid inputs are counted and rejected; they never enter latest or history buffers.

Illustrative normalized record:
```json
{"record_id":"r-001","version":1,"type":"vibration","machine_id":"M01","session_id":"s-demo-001","source":"SIMULATED","ts_ms":123456,"scenario":"NORMAL","host_received_at":"2026-12-10T00:00:00.000Z","ax_g":0.01,"ay_g":-0.02,"az_g":1.0}
```

## TASK-004 feature and FFT contract

`GET /api/processing/status` reports `implemented`, `state`, `machine_id`, `session_id`, `source`, `window_seconds`, `update_interval_seconds`, `min_samples`, `last_processed_at`, `last_ready_window_id`, `quality`, and `reason`. States are `NOT_RUNNING`, `WAITING_FOR_DATA`, `READY`, `INVALID_SAMPLING`, `INVALID_DATA`, `SCENARIO_TRANSITION`, `STALE`, and `ERROR`. `GET /api/system/status` also includes `processing_status`; `machine_condition` remains `NOT_EVALUATED`.

`GET /api/machines/M01/features/latest` returns `{state, historical, window, reason}`. A window has `feature_schema_version: 1`, `window_id`, `machine_id`, `session_id`, `source`, nullable `scenario`, `start_ts_ms`, `end_ts_ms`, UTC `processed_at`, `status`, `historical`, `quality`, nullable axis objects `x/y/z`, nullable `combined_dynamic_rms_g`, `temperature_c`, `temperature_freshness`, `temperature_trend_c_per_min`, `model_feature_columns`, nullable `model_feature_values`, `feature_ready`, and `reason`. Source timestamps are milliseconds since simulation session start, not wall-clock dates. `quality` contains `status`, `target_rate_hz`, nullable `effective_rate_hz` and `fft_rate_hz`, `sample_count`, `observed_duration_s`, median/min/max/std interval milliseconds, relative jitter, largest gap, `resampled`, and warnings. Quality statuses are `UNAVAILABLE`, `UNIFORM`, `RESAMPLED`, `INVALID`.

Each axis object has `mean_g`, population `std_g`, `raw_rms_g`, `dynamic_rms_g`, `peak_to_peak_g`, `max_abs_dynamic_g`, and nullable `dominant_frequency_hz`. Dynamic acceleration is raw acceleration minus that window's axis mean. Combined dynamic RMS is the square root of the sum of squared per-axis dynamic RMS values. Mean removal is not full orientation compensation. A constant axis has no dominant frequency. Missing temperature or dominant frequency stays null; missing trend stays null. `feature_ready` is true only when every ordered future model input is present. No model is trained or run here.

The fixed future ML order is `dynamic_rms_x`, `dynamic_rms_y`, `dynamic_rms_z`, `peak_to_peak_x`, `peak_to_peak_y`, `peak_to_peak_z`, `dominant_frequency_x`, `dominant_frequency_y`, `dominant_frequency_z`, `temperature_c`. Metadata and temperature trend are excluded. Neither missing features nor scenario labels are converted to numeric stand-ins.

`GET /api/machines/M01/fft/latest` returns `{state, historical, spectrum, reason}`. A spectrum carries window/session/machine/source/scenario/processing metadata, `effective_rate_hz`, `fft_rate_hz`, `frequency_resolution_hz`, `nyquist_hz`, `resampled`, one shared `frequency_hz` array, three per-axis amplitude arrays in g, and three nullable dominant frequencies. It is a Hann-windowed, coherent-gain-normalized **one-sided amplitude spectrum**, not a power spectral density. DC is suppressed; DC and the even-length Nyquist bin are not doubled. Invalid windows return no spectrum. `GET /api/machines/M01/features/history?limit=100&session_id=...` returns chronological bounded windows (limit 1–300); stopped/older-session windows are historical. All results are in-memory and disappear on API restart.

## Inference result and alert
Inference result: `result_id`, `window_id`, `session_id`, `source`, `machine_id`, `model_id`, `model_version`, `model_origin` (`SYNTHETIC_DEMO` or `PHYSICAL_CALIBRATION`), `feature_schema_version`, `anomaly_score` (nullable when not inferred), `condition`, `reason`, `assessed_at` (UTC). State the score direction in model metadata; do not interpret it as a probability. Alert: `alert_id`, `result_id`, `machine_id`, `source`, `session_id`, `created_at`, `severity` (rule-defined), `status`, `message`, `suggested_action`, `impacted_machine_ids`. Alerts never claim confirmed failures of virtual nodes.

Illustrative result and alert:
```json
{"result_id":"a-001","window_id":"w-001","session_id":"s-demo-001","source":"SIMULATED","machine_id":"M01","model_id":"demo-1","model_version":"1","model_origin":"SYNTHETIC_DEMO","feature_schema_version":1,"anomaly_score":-0.12,"condition":"ANOMALOUS","reason":"illustrative demo threshold","assessed_at":"2026-12-10T00:00:02Z"}
{"alert_id":"al-001","result_id":"a-001","machine_id":"M01","source":"SIMULATED","session_id":"s-demo-001","created_at":"2026-12-10T00:00:02Z","severity":"REVIEW","status":"OPEN","message":"Illustrative anomaly; inspect motor and downstream dependencies","suggested_action":"Check sensor mounting and motor operation","impacted_machine_ids":["M02","M03"]}
```

## Machine and graph schemas
Machine: `machine_id`, `name`, `kind` (`PHYSICAL`/`VIRTUAL`), `enabled`, optional description. Directed edge: `from_machine_id`, `to_machine_id`, `dependency_type`, `rule_version`; direction means the target may be affected by the source. Proposed example edges: `M01→M02`, `M01→M03`, `M02→M04`, `M03→M04`, `M04→M05`. They are demonstration dependencies, not measured industrial relationships. Graph response includes nodes, edges, and per-node `impact` with a rule/reason and source result reference.

## Validation, clocks and absence
- Enforce JSON syntax, supported version/type, required fields, finite numbers, plausible configurable sensor bounds, known machine ID, permitted source and maximum line length. Do not claim exact hardware ranges before verification.
- Reject invalid lines with reason and counted diagnostics; continue processing subsequent lines. Prevent malformed or unknown records from influencing model or graph. Protect logs from secret or uncontrolled raw content.
- Keep device time and host time distinct. Device `ts_ms` is monotonic only within a continuous device epoch. Detect backward jumps, counter rollover, duplicate sequence/time, and restart; use sequence/device ID and connection context where available. Start a new device epoch or session when restart is detected. Never infer wall-clock dates from device milliseconds.
- Define per-stream freshness limits during implementation based on measured cadence; classify missing, stale and disconnected separately. A missing temperature does not block vibration storage but may block inference if the model requires temperature. No last-known value may silently be shown as current.
- On source switch, start a new session and reset live buffers; historical source labels and timestamps remain unchanged.

## TASK-003 operational rules
- Only `SIMULATED` can be selected or started. `REPLAYED` and `LIVE_HARDWARE` are valid future identifiers but API selection returns 501. The simulator starts stopped, with no active source or readings. Selecting `SIMULATED` alone does not start acquisition.
- Default configurable synthetic targets: vibration 100 Hz, temperature 1 Hz; normal 15 Hz vibration around 30 °C; abnormal vibration adds amplitude, 30 Hz content and noise; elevated temperature ramps toward 55 °C at 0.2 °C/s. These are demonstration values, not motor ratings, fault diagnoses, or measured sample rates. The two producers schedule independently on monotonic time. `ts_ms` is elapsed monotonic time since the session began; `host_received_at` is a separate UTC clock value.
- Accepted M01 acceleration values must be finite and within configured ±32 g by default; temperatures must be finite and within -55 to 125 °C. The limits are adjustable, and unusual in-range readings remain valid. Version/type/source, machine/session ID, required fields, nonnegative integer timestamp and scenario placement are validated. Rejections increment a counter and do not replace the latest valid reading.
- In-memory deques default to 6,000 vibration and 300 temperature records **per retained session**, with at most eight retained sessions. The oldest session is evicted when this cap is exceeded. `GET /api/machines/M01/history` returns up to 500 chronological records of one type from the current or explicitly requested retained session. All in-memory data disappears on API restart.
- `POST /api/simulation/start` is idempotent while running and ignores a new scenario in that case; use `/api/simulation/scenario` to change it without changing session ID. Stop is idempotent. Starting after stop creates a new session. A stopped session's readings remain available as historical data; `active_data_source` is null. Freshness uses monotonic elapsed time with separate 2 s vibration and 5 s temperature thresholds, and is independent of running/stopped status.
- `GET /api/system/status` separates API health, selected/active source, acquisition state, freshness, counts, hardware `NOT_IMPLEMENTED`, and machine condition `NOT_EVALUATED`. The NORMAL simulator scenario never sets machine condition NORMAL. Frontend polls about once per second and hides readings as unavailable if the backend disconnects.
