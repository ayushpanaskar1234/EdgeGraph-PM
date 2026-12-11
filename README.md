# EdgeGraph-PM

EdgeGraph-PM is a second-year engineering academic prototype for local machine condition monitoring and graph-based dependency impact analysis. One DC motor will be physical; downstream machines will be virtual demonstrations. The planned pipeline is source-labelled ingestion → validation → vibration features → Isolation Forest assessment → directed graph impact → SQLite/FastAPI → React dashboard. Potential graph impact is not a confirmed failure.

## Current status
TASK-009 keeps the seven-page responsive dashboard and adds synthetic sampling reliability, an independent temperature advisory, processing counters, and Windows launcher scripts. SQLite preserves accepted readings, sessions, feature windows, model inferences, confirmed anomaly events and event-related graph impact snapshots. M01 is the planned physical test machine but currently has only simulated readings; M02–M05 are virtual and unmonitored. The simulator starts **stopped**. Replay and serial hardware remain unimplemented. The API health result means only that the API process responds.

## Verified prerequisites on this Windows workspace
- Python **3.13.7** at `C:\Users\asus\AppData\Local\Programs\Python\Python313\python.exe` (Python 3.15.1 is also present but was not used for the virtual environment).
- pip **26.2.1** with Python 3.13; Node.js **24.22.1**; npm **11.19.1**; Git **2.56.0.windows.2**.
- Vite 8.4.2 requires Node `^20.19.0 || >=22.12.0`; Node 24.22.1 satisfies this. Tailwind CSS 4.3.5 uses `@tailwindcss/vite` and `@import "tailwindcss"`.

## Backend setup, model training and startup (PowerShell)
For the simplified Windows procedure, run `& .\scripts\setup.ps1` once and `& .\scripts\start.ps1` from the repository root. The launcher checks model artifacts and ports, starts both services on localhost, and reports the dashboard URL. Stop its tracked processes with `& .\scripts\stop.ps1`. Run `& .\scripts\train-model.ps1` only if the synthetic model artifacts are absent or explicitly need regeneration. Scripts do not change global PowerShell policy. The commands below are the manual fallback.

From the repository root:
```powershell
Set-Location .\backend
& 'C:\Users\asus\AppData\Local\Programs\Python\Python313\python.exe' -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.machine_learning.trainer
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Direct backend dependencies are version-pinned in `backend/requirements.txt`. Environment overrides are listed in `backend/.env.example`; no `.env` file is required for defaults. Open [API docs](http://127.0.0.1:8000/docs) or request [health](http://127.0.0.1:8000/api/health).

Training generates 500 independent two-second NORMAL synthetic windows near 80 Hz with modest amplitude, noise, frequency, phase, temperature and timestamp variation. It uses the same signal-processing and ten-feature validation code as live inference. It evaluates separate synthetic sessions, then saves `backend/data/models/isolation_forest.joblib` and `isolation_forest.metadata.json`. Both generated files are ignored by Git; regenerate them after cloning. Restart the backend after training. The API starts without an artifact and reports `NOT_TRAINED`. Only the fixed trusted local artifact path is loaded; never load an untrusted Joblib file.

## Frontend setup and startup (a second PowerShell window)
From the repository root:
```powershell
Set-Location .\frontend
npm ci
npm run dev
```
The dashboard's Machine Dependency Network shows directed example edges and weights. Select a machine for its condition and dependency context, or run BFS/DFS from a chosen node. Zoom, pan and Fit graph operate on the visualization. For a live impact demonstration, start NORMAL simulation, wait for eligible model predictions, change to ABNORMAL_VIBRATION and wait for **two actual eligible anomalous predictions** to confirm an event. The scenario choice itself never activates impact. A return to three eligible normal predictions resolves the event. Stopping or stale data makes current impact unavailable.

The demonstration edges are M01→M02 (0.8), M01→M03 (0.6), M02→M04 (0.7), M03→M04 (0.5), and M04→M05 (0.9). The strongest path wins at converging nodes: an active M01 event yields indices 1.0, 0.8, 0.6, 0.56, 0.504. These decimal indices express configured dependency propagation, not failure probabilities or measured faults.
Open [dashboard](http://127.0.0.1:5173/). The default API base URL is `http://127.0.0.1:8000`. To change it, copy `frontend/.env.example` to `frontend/.env` and edit `VITE_API_BASE_URL` before starting Vite. Both local frontend origins (`localhost:5173` and `127.0.0.1:5173`) are allowed by backend CORS.

## Dashboard navigation

The sidebar and mobile menu open **Overview** (`/`), **Live Monitoring** (`/monitoring`), **Signal Analysis** (`/signal-analysis`), **AI Diagnostics** (`/diagnostics`), **Machine Network** (`/network`), **Alerts & History** (`/history`), and **System Settings** (`/settings`). Browser back and forward work. The shared control bar starts, stops and changes the existing synthetic scenario through the backend; changing pages does not create a session. Overview shows actual current metrics and a light network summary. Monitoring shows independent sensor streams; analysis shows the backend FFT, features and timing warnings; diagnostics shows the signed model score and synthetic provenance; network keeps the interactive graph and traversal tools; history reads bounded SQLite pages; settings shows actual API, model, database and pending hardware status.

For a demonstration, start Normal, visit Monitoring and Signal Analysis after a complete sampling window, then inspect the signed score in AI Diagnostics. Switch to Abnormal Vibration and wait for actual eligible predictions; two consecutive anomalous predictions confirm an event. Machine Network then shows potential downstream impact. Return to Normal for three eligible normal predictions to resolve the event, stop acquisition, and inspect the saved session and event in Alerts & History. Windows timing gaps can delay or prevent an eligible window, so scenario selection alone never guarantees an alert. All measurements remain labelled `SIMULATED`; saved results are historical and do not set the current condition.

## Use the simulator
With both servers running, open the dashboard and choose Normal, Abnormal Vibration, or Elevated Temperature. Click **Start Simulation**. The dashboard labels all generated values **SIMULATED DATA**. Changing the scenario while running keeps the same session; **Stop Simulation** leaves the last values visible as historical. Starting again creates a new session. The dashboard polls the API about once per second. API restart clears all in-memory readings and counts.

After roughly two seconds of valid vibration samples, the dashboard shows X/Y/Z vibration history, temperature history, a backend-computed FFT spectrum with axis selection, extracted features and sampling quality. Scenario transitions wait until a complete single-scenario window exists. A timing gap or severe jitter suppresses the FFT and shows the reason. The observed rate is calculated from source timestamps; the 100 Hz setting is a target. The temperature trend needs at least five readings over four seconds. These values are synthetic signal descriptions, not machine-health diagnoses.

When the synthetic model is READY, each new eligible feature window receives an Isolation Forest prediction. `NORMAL` and `ANOMALY` are model classifications of synthetic patterns, not verified motor states. The signed `decision_function_score` is positive for inliers and negative for outliers around a zero boundary; it is **not** a probability or health percentage. Two consecutive eligible anomalies confirm one event; three consecutive eligible normal predictions resolve it. Invalid windows reset counters, and stopping/session changes end active events without claiming resolution. The dashboard labels old scores historical and current unavailable states explicitly. In-memory live histories reset on API restart; saved history is available through the SQLite history routes.

## Saved history and database

On backend startup, schema version 1 is created at `backend/data/edgegraph.db` by default. Set `EDGEGRAPH_DATABASE_PATH` in `backend/.env` to use another local path. Startup seeds and verifies the five configured machines and five directed edges. SQLite foreign keys, WAL and a 5-second busy timeout are enabled. An incompatible existing database is reported unavailable; it is never silently replaced. The database file and its WAL/SHM sidecars are ignored by Git.

The **SQLite persistence** panel shows availability, writer state, saved sensor records in this API run, pending operations, failures and drops. A running simulator can briefly have pending writes. `DEGRADED` or `UNAVAILABLE` means some history may be missing even if live acquisition continues. Select a **Saved session** to see stored vibration, temperature, features and signed inference scores; select a **Saved anomaly event** to see its saved ACTIVE and terminal graph impact snapshots. These historical views retain `SIMULATED` provenance and never set current machine condition. Lists use bounded pages; charts show recent segments of a selected session. Historical FFT arrays are not stored.

For a backup, stop the backend and copy the database file after it exits, including any remaining `-wal` and `-shm` sidecars if present. Alternatively use SQLite's online backup facility while the backend runs. Keep the database out of version control. Version 1 has no automatic migration or retention policy, so back up before upgrading schema and monitor file growth.

Defaults are a **target** 100 Hz vibration stream and 1 Hz temperature stream. Normal synthesis uses a roughly 15 Hz periodic signal, small noise, a Z-axis gravity offset and about 30 °C. Abnormal Vibration adds amplitude, a 30 Hz component, noise and occasional impulses. Elevated Temperature ramps toward an illustrative 55 °C. These are scenario inputs, not detected faults or physical operating limits. One observed 200-record vibration history during TASK-003 corresponded to about 79 records/s; exact timing is not guaranteed.

## Available API
| Method and path | Purpose |
|---|---|
| `GET /` and `GET /api/health` | API availability only |
| `GET /api/system/status` | Source, acquisition, processing/model states, current model condition and independent temperature advisory |
| `GET /api/simulation/status` | Selected scenario, session and configured target rates |
| `POST /api/simulation/start` | Start; body `{"scenario":"NORMAL"}`; idempotent while running |
| `POST /api/simulation/stop` | Stop; safe to repeat |
| `POST /api/simulation/scenario` | Change scenario without changing the running session |
| `POST /api/data-source/select` | Select `SIMULATED` or `LIVE_HARDWARE` without starting; `REPLAYED` returns 501 |
| `GET /api/hardware/ports` and `/status` | Discover serial ports and inspect connection, device identity, sensor flags and freshness |
| `POST /api/hardware/connect` and `/disconnect` | Explicitly open or close one detected COM port; simulation must be stopped |
| `GET /api/machines/M01/latest` | Latest readings or null, with status and freshness |
| `GET /api/machines/M01/history?type=vibration&limit=100` | Chronological bounded history; `temperature` and a retained `session_id` are also supported |
| `GET /api/processing/status` | Current worker state, window settings, sampling quality and session counters |
| `GET /api/machines/M01/features/latest` | Latest typed feature window or explicit unavailable state |
| `GET /api/machines/M01/features/history?limit=100` | Up to 300 retained feature windows; optional `session_id` |
| `GET /api/machines/M01/fft/latest` | Latest valid one-sided amplitude spectrum or null |
| `GET /api/model/status` | Model readiness, provenance, version and reason |
| `GET /api/model/metadata` | Non-secret training assumptions and held-out synthetic evaluation |
| `GET /api/machines/M01/anomaly/latest` | Current or explicitly historical inference result and signed score |
| `GET /api/machines/M01/anomaly/history?limit=100` | Bounded per-session inference history, up to 300 |
| `GET /api/alerts?limit=100` | Bounded in-memory confirmed anomaly events, up to 100 |
| `GET /api/machines` and `/api/machines/M04` | Machine metadata, current states and dependencies |
| `GET /api/graph` | Five-node snapshot, edges and current impact availability |
| `GET /api/graph/traversal?start_machine_id=M01&algorithm=BFS` | Ordered BFS or DFS and shortest dependency distances |
| `GET /api/graph/impact` | Current confirmed-event driven dependency indices and strongest paths |
| `GET /api/database/status` | SQLite availability and writer counts/errors |
| `GET /api/history/sessions` and `/{session_id}` | Bounded saved session list and detail/counts |
| `GET /api/history/sessions/{session_id}/readings` | Stored vibration or temperature with `record_type`, `limit`, `offset` |
| `GET /api/history/sessions/{session_id}/features` and `/inferences` | Stored processed windows and model results |
| `GET /api/history/alerts` and `/{event_id}` | Bounded persistent event list and detail |
| `GET /api/history/alerts/{event_id}/impact` | Saved event impact snapshots |

Only M01 has readings. Sensor history limit is 1–500; feature and inference history limits are 1–300. Requests and response schemas are visible in [Swagger docs](http://127.0.0.1:8000/docs). `REPLAYED` remains unsupported. `LIVE_HARDWARE` serial software is implemented but has not been compiled or verified with actual hardware. The model applies to `SIMULATED` data only; physical motor calibration has not happened. Invalid, missing, stale or stopped data cannot yield a current `NORMAL` condition.

Signal processing uses 2 second source-time windows, updates about once per second, and requires 64 samples. Moderate interval jitter triggers linear interpolation for FFT on a grid at the observed effective rate. Duplicate or backward timestamps, gaps above 3 times the median interval, or relative jitter above 0.5 invalidate the spectrum. A long synthetic scheduler stall can still cause invalid windows; no FFT is shown for them. Mean removal handles DC/gravity offsets only approximately, and an FFT peak cannot identify a fault. Window length determines true frequency resolution (roughly 0.5 Hz here); zero padding would not improve it. Nyquist depends on the observed FFT rate.

## Checks
```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
Set-Location ..\frontend
npm run typecheck
npm run test
npm run build
```
There is no lint script configured. The tests cover API availability, simulation, ingestion, signal processing, model training/load/compatibility, inference/events/APIs, and frontend controls/states. They do not validate physical hardware or industrial detection accuracy.

## Project documents
- [Software demonstration guide](docs/DEMO_GUIDE.md)
- [Project specification](docs/PROJECT_SPEC.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Data contract](docs/DATA_CONTRACT.md)
- [Implementation plan](docs/IMPLEMENTATION_PLAN.md)
- [Architectural decisions](docs/DECISIONS.md)
- [Task log](docs/TASK_LOG.md)
- [Test plan](docs/TEST_PLAN.md)
- [Agent guide](AGENTS.md)

## TASK-009 reliability notes

Synthetic vibration samples now use a 100 Hz **generated source-time grid** in small batches (at most eight records per catch-up). `host_received_at` still records actual delivery time; the grid does not describe physical sensor timing. A long event-loop stall skips old grid positions, leaving an honest gap for the existing sampling validator. Severe gaps, duplicates and incomplete windows still suppress FFT and inference. The 2-second window, ten-feature schema, and trained Isolation Forest artifact are unchanged. The source-time rate can be exactly 100 Hz while wall-clock delivery intervals vary. Session-scoped attempted, ready, invalid-sampling, insufficient-data and feature-ready counts appear in `/api/processing/status`.

`/api/system/status` now includes a rule-based temperature advisory. For `SIMULATED` only, the demonstration warning activates at 40 °C and clears below 38 °C; thresholds can be set with `EDGEGRAPH_SIMULATED_TEMPERATURE_WARNING_C` and `EDGEGRAPH_SIMULATED_TEMPERATURE_CLEAR_C`. These are **not physical safety limits**. Missing, stale, stopped, or incompatible-source readings do not yield a current below-threshold result. The rule neither changes the model classification nor triggers graph impact. Advisory state is in memory and is not saved as a separate alert type. `REPLAYED` remains deferred and returns 501 if selected; `LIVE_HARDWARE` serial software is prepared for verification.

## TASK-010A USB serial preparation

The backend and dashboard can discover COM ports, explicitly connect/disconnect one port, validate versioned JSONL from the prepared ESP32 sketch, and route physical-source readings through common ingestion, processing and SQLite. Physical data stays `LIVE_HARDWARE`; the synthetic model returns `INCOMPATIBLE_SOURCE` and physical temperature advice is `NOT_CONFIGURED`. With no identified device, no physical readings are shown. See the [serial protocol](docs/SERIAL_PROTOCOL.md), [firmware source](firmware/esp32_edgegraph_pm/README.md), [hardware safety notes](docs/HARDWARE_SETUP.md), and [calibration plan](docs/PHYSICAL_CALIBRATION_PLAN.md). No physical board or sensor was connected for TASK-010A.

See [the demonstration guide](docs/DEMO_GUIDE.md) for the full workflow and troubleshooting. Database version 1 has no retention or automatic migration. For a consistent backup, stop the backend and copy the SQLite database after shutdown, or use SQLite's online backup API; do not copy a live WAL database file alone. Abrupt termination can lose queued operations, and writer failures appear in database status. The existing Starlette/httpx TestClient warning and large Plotly build advisory remain.
