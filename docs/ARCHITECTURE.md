# Architecture

TASK-015 adds `LiveAlertService`, which observes transitions from the authoritative temperature advisory and anomaly event services. It maintains a bounded in-memory stream for `/api/notifications/ws` and `/api/notifications/live`, and queues real transition records through the existing SQLite writer into `notification_events` (schema version 3). `/api/notifications/history` reads saved records with category, severity, source, and state filters. Frontend `NotificationProvider` deduplicates WebSocket and polling delivery, keeps session-scoped active alerts, and stores read/acknowledgement plus UI preferences in browser local storage. These UI actions do not change the underlying advisory or anomaly event. Test notices are browser-only. No graph rule or ML model is changed.

This diagram shows the original synthetic pipeline. Simulation → common validation → bounded in-memory readings → source-time features → synthetic Isolation Forest inference and events → NetworkX graph analysis, with an asynchronous SQLite persistence branch and bounded history APIs, is implemented. TASK-010A added USB serial into common ingestion; physical firmware and sensor behavior remain unverified. Replay remains proposed. See [data contract](DATA_CONTRACT.md) and [decisions](DECISIONS.md).

```mermaid
flowchart LR
  S[Simulation] --> I[Common ingestion]
  R[Replay] --> I
  U[ESP32 USB serial] --> I
  I --> V[Validation and timestamps]
  V --> W[Windowing and signal features]
  W --> M[Isolation Forest assessment]
  M --> G[NetworkX dependency analysis]
  V --> D[(SQLite via SQLAlchemy)]
  W --> D
  M --> D
  G --> D
  D --> A[FastAPI]
  A --> F[React dashboard]
```

## Responsibilities and flow
TASK-009 changes only the synthetic producer timing: each stream uses its own monotonic deadline and generates due samples on a source-time grid in batches of no more than eight. The grid represents generated signal time, while `host_received_at` records actual delivery. Long stalls skip grid positions instead of inventing unbounded backlog; processing still rejects a resulting large gap. Ingestion and SQLite writer remain separate from the processing worker, which computes FFT/features in a thread and invokes the unchanged synthetic Isolation Forest. `TemperatureAdvisoryService` reads the latest validated active-session temperature, applies a source-specific 40 °C / below-38 °C demonstration hysteresis rule, and exposes it through system status. It neither changes model inference nor graph propagation. Replay and hardware ingestion remain unimplemented.

`/api/processing/status` reports counters scoped to the current or most recently stopped session. They reset when a new session is processed. The dashboard reuses its existing one-second system-status poll for the advisory; it adds no polling endpoint. The Windows launcher starts one backend and one frontend localhost process and tracks their PID/start time in ignored `.run/` state.

TASK-003: `SimulationSource` schedules independent vibration and temperature producers using monotonic deadlines. Both send typed internal source-record dictionaries through `IngestionService`, which validates version, IDs, source, scenario, timestamps, finite measurements and configured ranges. It preserves source/session/source time, adds a UTC host time and record ID, increments accepted/rejected counters, and stores valid records in locked, bounded per-session deques. Invalid records are counted and logged by reason without becoming latest data. `AcquisitionManager` owns source selection, idempotent start/stop, scenario changes and lifecycle cleanup through FastAPI lifespan. Simulation is off at startup; selecting its source does not start it. Replay and serial adapters and wire parsing remain future work.

The implemented read path is `IngestionService` → bounded sensor buffers → `ProcessingService` → `AnomalyDetectionService` → typed sensor, processing and model APIs → centralized frontend API client → React dashboard. The dashboard polls about once per second and disables controls during mutations. A stopped source retains labelled historical readings, features and inference results but current machine condition becomes `NOT_EVALUATED`. A disconnected backend makes current values unavailable. All in-memory data resets on application restart.

TASK-004 selects a 2 second source-time window every 1 second, with at least 64 samples. It checks session/source/scenario, timestamp order, duration, interval jitter and largest gap. The actual effective rate is `(N-1)/duration_s`; the configured 100 Hz is separately retained as a target. Jitter above 0.10 and at most 0.50 triggers linear interpolation on a uniform grid at that effective rate. A gap above three median intervals, worse jitter, duplicates or backward timestamps invalidate FFT. Per-axis raw statistics and mean-removed dynamic RMS remain separate. The Hann-windowed real FFT uses coherent-gain one-sided amplitude normalization, suppresses DC and reports nullable non-DC peaks. Temperature is aligned by session/source and source timestamp, and its trend uses at least five samples over four seconds in a 15 second history. Missing data remains null.

`ProcessingService` is created in FastAPI lifespan, runs one task, dispatches numerical work to a thread, discards obsolete in-flight sessions, and keeps at most 300 feature windows plus one latest FFT. The sensor ingestion lock only protects copying bounded buffers. Results have explicit ready, insufficient, invalid, stale and stopped states. Routes are `/api/processing/status`, `/api/machines/M01/features/latest`, `/features/history`, and `/fft/latest`. React uses real sensor histories for Plotly vibration and temperature charts and the backend spectrum for the FFT chart.

TASK-005's offline trainer generates independent seeded sessions with the existing simulator and `process_window`, validates the ten-feature contract, fits an unscaled Isolation Forest on NORMAL synthetic windows only, and evaluates held-out sessions for three scenarios. It writes a Joblib model and JSON metadata/checksum to the fixed ignored `backend/data/models` directory. At API startup, `ModelStore` loads only that trusted path and checks feature order, source applicability, schema, library versions, model type and hash; absent or invalid artifacts leave acquisition and processing available. The application never retrains on startup.

The existing processing worker passes each new eligible window to `AnomalyDetectionService`. It checks freshness, session/source/window identity and model readiness, extracts the same ten fields, and runs `predict` and `decision_function` in a worker thread. Inference history is bounded to 300; two consecutive eligible anomalies confirm one event, three eligible normals resolve it, and invalid windows reset counters. Events are bounded to 100 in memory. Descriptive training quantiles support conservative inspection suggestions without claiming causal explanation. `/api/model/status`, `/metadata`, `/machines/M01/anomaly/latest`, `/anomaly/history`, and `/api/alerts` expose this state; `/api/system/status` reports current model condition. The frontend shows signed scores, score history, model provenance and events. This synthetic model cannot classify physical data. TASK-006 graph service uses this confirmed event state to show potential downstream dependency impact, not confirmed failures.

## Persistence overview

FastAPI lifespan creates the SQLite engine, validates schema version 1, seeds and verifies graph metadata against the authoritative graph configuration, then starts one writer thread. Accepted normalized readings, session lifecycle changes, each processed window, actual inference results and event updates enter its ordered bounded queue. The worker groups up to 200 operations or one second into a transaction. A failed transaction rolls back and is counted; SQLite lock errors get at most two retries. The sensor admission threshold reserves 1,000 of 6,000 slots for other operations. Shutdown stops producers before draining the queue with a six-second bound. Live acquisition remains separate from storage errors and `/api/database/status` exposes them.

On restart, old `RUNNING` sessions become `INTERRUPTED` and old `ACTIVE` events become `ENDED`, with an explicit unknown exact end time. Current condition and graph impact are recomputed only from the new live session; stored history cannot make them current. Read-only history queries use SQLAlchemy sessions, indexed timestamp order, filters, total counts and limit/offset pages (1–500). Only event transitions produce impact snapshots, keyed by event and status; graph reads do not write. FFT arrays are not persisted. Version 1 has no schema migration or retention job.

```mermaid
erDiagram
  schema_version { int version PK }
  machines ||--o{ monitoring_sessions : monitors
  machines ||--o{ dependency_edges : source_or_target
  monitoring_sessions ||--o{ sensor_readings : contains
  monitoring_sessions ||--o{ feature_windows : contains
  feature_windows ||--o{ inference_results : evaluates
  monitoring_sessions ||--o{ anomaly_events : reports
  anomaly_events ||--o{ impact_snapshots : captures
  monitoring_sessions ||--o{ impact_snapshots : contains
```

`sensor_readings` has separate nullable acceleration and temperature columns with a type check, unique record ID, both source millisecond and UTC receipt timestamps, source, scenario and protocol version. `feature_windows` and `inference_results` retain typed query fields plus validated nested JSON payloads. Inference uniqueness is `(window_id, model_version)`; event ID is stable across lifecycle updates. Edge uniqueness includes graph version. Foreign keys and query indexes are declared in `models/database.py`; source timestamps alone are not unique.

## API overview
All responses use defined IDs, units, source/session metadata, time fields, and explicit state/error shapes. `GET /api/health` reports process health; `/api/system/status` reports selected source, connection/data freshness, session and pipeline state. `/api/machines` lists machines; `/{machine_id}` metadata; `/latest` latest valid observations and assessment or unavailable reason; `/history` bounded records with `from`, `to`, `limit` and stable cursor or offset; `/api/alerts` similarly bounded; `/api/graph` nodes, directed edges and potential impact; `/api/model/status` model readiness, version and provenance. `POST /api/simulation/start`, `/stop`, and `/api/data-source/select` control local source state. Reject invalid IDs, source names, ranges and limits with 4xx validation errors; return a clear conflict for incompatible source transitions, and 503 for unavailable hardware/model where appropriate. Define response schemas and exact limits during API implementation. HTTP polling is the initial update mechanism.

## Frontend
TASK-008 uses one `Dashboard` state owner for API connection, acquisition, current source/session, latest readings, processing, model and database status. A small path mapper and History API provide seven stable routes, back/forward handling and an unknown-path Overview fallback without a router dependency. `AppShell` owns the sidebar, mobile menu, header and one global simulation control bar. `WorkspacePages` renders Overview, Live Monitoring, Signal Analysis and Settings from shared typed data; the existing AI, graph and persistence panels are mounted only on their respective pages. Navigation does not call acquisition controls or change the session. History selection stays inside its own component and cannot overwrite live state.

The polling loop fetches a core status group about once per second, then requests page-specific data: sensor histories for Overview/Monitoring, FFT for Signal Analysis, metadata/score history/events for Diagnostics, graph for Overview/Network, and simulation configuration for Settings. The history page loads bounded SQLite lists on entry and refreshes them every ten seconds while mounted; detailed charts load on selection. Poll requests carry a local revision so a response from an old route or session cannot replace current data. The latest reading and derived histories are checked against the current session before display. On API disconnection the shared view clears current values and disables simulation controls; saved history remains independent in SQLite.

Plotly is dynamically imported by the chart wrapper. TASK-008 also lazy-loads the AI, Cytoscape network and history workspaces, so the initial bundle excludes their code. The graph component preserves its Cytoscape instance during same-page polling and disposes it on unmount. Cards/tokens use a local dark theme, tabular metrics, text status labels, visible keyboard focus and responsive sidebar-to-menu behavior. No arbitrary health percentages or synthetic measurements presented as physical values.

## TASK-006 graph analysis

`graph/config.py` is the centrally editable, typed configuration for five example machines and five weighted directed edges. `DependencyGraph` validates references, duplicates, self edges, finite weights in [0,1], and DAG structure at startup. Graph queries return sorted identifiers; BFS and DFS use sorted successors. `impact.py` traverses in topological order, multiplying edge weights and selecting the maximum path at converging nodes.

`GraphAnalysisService` computes read-only snapshots on request. It uses the current processing window, actual anomaly result, session and source, and the existing confirmed ACTIVE event; it does not run an ingestion worker or infer from scenario labels. Stale/stopped/non-ready inference yields `UNAVAILABLE` with null indices. A first anomalous prediction yields `PENDING_CONFIRMATION`. An active event continues through recovering normal predictions until TASK-005 resolves it. Virtual machines remain `NOT_MONITORED` regardless of impact. The API exposes machine list/details, graph snapshot, traversal and impact. Cytoscape updates node/edge styles during polling without resetting the user's pan and zoom; it destroys its instance on unmount.

## Repository structure after TASK-007
```text
backend/app/{api,core,database,models,schemas,services,ingestion,simulation,signal_processing,machine_learning,graph}/
backend/tests/
frontend/src/{components,pages,services,types,hooks}/
docs/
```
`ingestion/`, `simulation/`, `signal_processing/`, `machine_learning/`, `graph/`, `database/`, `models/`, their services, typed schemas and API routes are operational for the synthetic demonstration. `firmware/` is proposed. The existing `GET /api/health` continues to mean API availability only. `VITE_API_BASE_URL` defaults to `http://127.0.0.1:8000`.
# TASK-010A serial extension

`firmware/esp32_edgegraph_pm` contains the current NTC sketch and configuration. The user reported an earlier Arduino IDE build in TASK-010B.1 and working sensor JSON in Serial Monitor. An explicit connect request selects a detected COM port. `serial_transport` owns PySerial, `serial_protocol` frames and strictly validates JSONL device identification, `device_clock` extends rollover and detects restart, and `serial_source` reads on one bounded blocking thread. `AcquisitionManager` admits one live acquisition source, creates a session, and passes validated physical readings to the existing `IngestionService`; processing and SQLite use shared contracts. The device's target vibration rate is passed to quality metadata, while observed/FFT rates come from timestamps. TASK-010B.7 exercised this path on COM3 with firmware 0.2.0, yielding READY features/FFT and saved physical-source records. Physical temperature calibration, sustained cadence and browser rendering remain unverified. The synthetic model and advisory reject physical source compatibility.

## TASK-024 authentication hardening

TASK-024 adds an SQLite `auth_rate_limits` table (schema v6) for single-instance authentication throttling. It is separate from the monitoring writer; atomic SQLite writes serialize concurrent limit checks. Authentication still uses server-side sessions, Origin/CSRF validation and backend role permissions. Security event retention is preview-only; no cleanup job deletes audit rows.

## TASK-025 backup and recovery

`BackupManager` runs SQLite's online backup to a staging directory, verifies a complete snapshot, then atomically finalizes it under `backend/data/backups/<UUID>/`. A manifest contains version/count/checksum metadata; project backups also contain existing model artifacts and a non-secret configuration allowlist. One process-local lock prevents overlapping creation/deletion; schedule preferences persist in a JSON file and default to disabled. Admin-only APIs expose progress, inventory, checks and statistics. A separate offline CLI validates and restores the database with a pre-restore safety copy and session revocation. No live restore endpoint exists.

## TASK-023 historical replay

`ReplayService` owns one process-local playback state separate from live ingestion and SQLite persistence. It pages original sensor rows in source-time and record-ID order (at most 256 per query) into bounded vibration/temperature deques. An asynchronous 50 ms tick uses a monotonic wall clock scaled by 0.5–10× to decide which recorded timestamps to deliver. The unchanged `process_window` function reads original timestamps, preserving sampling/FFT frequency independent of playback speed. Seek and restart clear windows, model confirmation counters and impact; stop clears current derivatives. A selected recorded session has its own playback ID and `REPLAYED` provenance; original rows are never copied to persistence. Simulation and hardware start reject active or paused replay, and replay play rejects active simulation or hardware. Source-compatible model scoring, if eligible, stays within replay state. It reuses the existing graph propagation calculation for a separate hypothetical impact display. Live alerts, sounds and desktop notifications are not produced by replay. API authentication middleware permits reads to viewers and only administrators to mutate playback. The current-process playback state is lost on restart by design.

The manager exposes `REPLAYED` as the active source in the common system/latest/history APIs during playing and paused states, with the replay ID and bounded replay records. Its `running` flag remains reserved for live acquisition, so the existing processing, anomaly, graph and alert workers cannot turn replay into a live event or persist it. Replay derivatives remain on `/api/replay/status`.
# TASK-010C.1 collection extension

The physical collection API reads the existing acquisition and processing streams and persists manual state boundaries, normal-session confirmation, and temperature comparisons in three additive SQLite tables. It does not introduce a second sensor pipeline. The physical exporter reads stored version 1 feature windows and applies annotation, source, quality, calibration, firmware and confirmation checks. The split tool allocates whole sessions only. These modules do not train or invoke a physical model.

## TASK-010C.2 offline assessment

`app.machine_learning.physical_vibration` defines a versioned nine-feature vibration-only extraction contract and reads four designated physical sessions through a read-only SQLite connection. `scripts/assess_physical_vibration.py` writes an ignored JSON assessment with per-session counts, state/quality exclusions, original 300/100 target shortfall and an explicit hardware blocker. It does not fit or load a model, change the existing synthetic ten-feature model, or enable physical inference.

With later user authorization, `app.machine_learning.physical_vibration_trainer` fits a separate offline Isolation Forest from the three designated training sessions and scores the held-out fourth session. `scripts/train_physical_vibration.py` writes an ignored physical-only Joblib artifact and JSON metadata under `backend/data/models/physical_vibration/`. The earlier assessment is retained as a historical snapshot. The live model loader and physical inference gate remain unchanged; temperature monitoring remains independent.

## TASK-010C.3 experimental physical assessment

`PhysicalModelStore` loads the separate trusted physical artifact and checks metadata, checksum, feature order and fitted shape independently of the synthetic model. Source-based model selection is exposed through `/api/model/selection`. Experimental live mode has an explicit control but cannot be enabled until hardware prerequisites are verified. `physical_inference.assess_saved_session` evaluates only eligible stored evaluation-session windows and returns historical scores, prediction sequence, event snapshots and graph impact. Its GET endpoint reads SQLite without changes; an explicit save POST reuses the existing inference/event/impact writer with historical provenance and stable keys. Historical impact uses the existing graph propagation function and is not current graph state.
