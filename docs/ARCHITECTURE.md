# Architecture

This diagram shows the proposed full design. TASK-004 implements simulation → common validation → bounded in-memory readings → source-time windows and signal features → FastAPI → React/Plotly. Replay, USB serial, ML, graph analysis and SQLite persistence remain proposed. See [data contract](DATA_CONTRACT.md) and [decisions](DECISIONS.md).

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
TASK-003: `SimulationSource` schedules independent vibration and temperature producers using monotonic deadlines. Both send typed internal source-record dictionaries through `IngestionService`, which validates version, IDs, source, scenario, timestamps, finite measurements and configured ranges. It preserves source/session/source time, adds a UTC host time and record ID, increments accepted/rejected counters, and stores valid records in locked, bounded per-session deques. Invalid records are counted and logged by reason without becoming latest data. `AcquisitionManager` owns source selection, idempotent start/stop, scenario changes and lifecycle cleanup through FastAPI lifespan. Simulation is off at startup; selecting its source does not start it. Replay and serial adapters and wire parsing remain future work.

The implemented read path is `IngestionService` → bounded sensor buffers → `ProcessingService` → processing and sensor API routes → centralized frontend API client → React dashboard. The dashboard polls about once per second, shows provenance and condition `NOT_EVALUATED`, and disables controls during mutations. A stopped source retains labelled historical readings and feature windows; a disconnected backend makes readings unavailable. All in-memory data resets on application restart.

TASK-004 selects a 2 second source-time window every 1 second, with at least 64 samples. It checks session/source/scenario, timestamp order, duration, interval jitter and largest gap. The actual effective rate is `(N-1)/duration_s`; the configured 100 Hz is separately retained as a target. Jitter above 0.10 and at most 0.50 triggers linear interpolation on a uniform grid at that effective rate. A gap above three median intervals, worse jitter, duplicates or backward timestamps invalidate FFT. Per-axis raw statistics and mean-removed dynamic RMS remain separate. The Hann-windowed real FFT uses coherent-gain one-sided amplitude normalization, suppresses DC and reports nullable non-DC peaks. Temperature is aligned by session/source and source timestamp, and its trend uses at least five samples over four seconds in a 15 second history. Missing data remains null.

`ProcessingService` is created in FastAPI lifespan, runs one task, dispatches numerical work to a thread, discards obsolete in-flight sessions, and keeps at most 300 feature windows plus one latest FFT. The sensor ingestion lock only protects copying bounded buffers. Results have explicit ready, insufficient, invalid, stale and stopped states. Routes are `/api/processing/status`, `/api/machines/M01/features/latest`, `/features/history`, and `/fft/latest`; `/api/system/status` includes the processing state. React uses real sensor histories for Plotly vibration and temperature charts and the backend spectrum for the FFT chart. No inference or health classification is performed.

The model service loads a Joblib artifact containing ordered feature names, preprocessing, Isolation Forest, version, training source and calibration label. It refuses inference for missing required features or incompatible schema. Scores and conditions are stored with data quality. Graph service uses NetworkX directed edges, BFS/DFS reachability, and configurable rule-based risk levels. Propagation starts from a valid anomalous physical source and describes potential downstream impact; it does not assert physical failures in virtual nodes.

## Persistence overview
SQLite via SQLAlchemy: `machines` (ID, name, physical/virtual), `sessions` (source, start/end, connection state, protocol version), `sensor_readings` (session/machine, type, both timestamps, values, validation state), `feature_windows` (session/machine, bounds, quality, features, sample metadata), `anomaly_results` (window/model, score, condition), `alerts` (result, state, creation/acknowledgment), `graph_edges` (from/to, rule/config version). Foreign keys link readings/windows to sessions and machines, results to windows, and alerts to results. Index readings on `(machine_id, session_id, host_ts_ms)` and `(session_id, type, device_ts_ms)`; windows/results/alerts on machine and descending time; edges on source and destination. Do not enforce uniqueness on device timestamp alone because rollover/restart may occur. Schema is proposed, not implemented.

## API overview
All responses use defined IDs, units, source/session metadata, time fields, and explicit state/error shapes. `GET /api/health` reports process health; `/api/system/status` reports selected source, connection/data freshness, session and pipeline state. `/api/machines` lists machines; `/{machine_id}` metadata; `/latest` latest valid observations and assessment or unavailable reason; `/history` bounded records with `from`, `to`, `limit` and stable cursor or offset; `/api/alerts` similarly bounded; `/api/graph` nodes, directed edges and potential impact; `/api/model/status` model readiness, version and provenance. `POST /api/simulation/start`, `/stop`, and `/api/data-source/select` control local source state. Reject invalid IDs, source names, ranges and limits with 4xx validation errors; return a clear conflict for incompatible source transitions, and 503 for unavailable hardware/model where appropriate. Define response schemas and exact limits during API implementation. HTTP polling is the initial update mechanism.

## Frontend
React/TypeScript currently implements controls, readings, Plotly time-series and FFT charts, feature and quality panels, loading/empty/error/disconnected states, and simulation/historical labels. Cytoscape graph, alerts and inspection guidance remain proposed. No arbitrary health percentages.

## Repository structure after TASK-004
```text
backend/app/{api,core,database,models,schemas,services,ingestion,simulation,signal_processing,machine_learning,graph}/
backend/tests/
frontend/src/{components,pages,services,types,hooks}/
docs/
```
`ingestion/`, `simulation/`, `signal_processing/`, acquisition and processing services, typed schemas and API routes are operational for synthetic M01 readings. `database/`, `models/`, `machine_learning/` and `graph/` remain empty placeholders. `firmware/` is proposed. The existing `GET /api/health` continues to mean API availability only. `VITE_API_BASE_URL` defaults to `http://127.0.0.1:8000`.
