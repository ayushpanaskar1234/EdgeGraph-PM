# EdgeGraph-PM agent guide

## Project
EdgeGraph-PM is a local academic prototype for monitoring one physical motor and showing potential downstream effects on virtual machines. It ingests vibration and temperature from simulation, replay, or an ESP32 over USB serial; extracts signal features; uses an Isolation Forest trained on normal data; and traverses a directed dependency graph. See [project specification](docs/PROJECT_SPEC.md), [architecture](docs/ARCHITECTURE.md), and [data contract](docs/DATA_CONTRACT.md).

## Stack
Python, FastAPI, Uvicorn, Pydantic, SQLite, SQLAlchemy, NumPy, Pandas, SciPy, scikit-learn Isolation Forest, Joblib, NetworkX, PySerial; ESP32 Arduino Core; React, TypeScript, Vite, Tailwind CSS, Plotly.js, Cytoscape.js; Pytest and suitable frontend tests. SQLite persistence and saved session/alert history are implemented. TASK-010B.7 accepted the user's NTC thermistor firmware metadata and verified a short read-only COM3 sensor ingestion, feature/FFT and SQLite run. The user reported a prior manual firmware build; the new raw ADC guard has not been rebuilt or uploaded. Physical temperature calibration and sustained operation remain unverified. TASK-023 added bounded, read-only historical replay with separate `REPLAYED` provenance and in-memory derivatives; no replay results are persisted by default.

## Working rules
- Work on one explicitly assigned task at a time. Do not start the next task without assignment. Follow [implementation plan](docs/IMPLEMENTATION_PLAN.md) and record completed work and actual verification in [task log](docs/TASK_LOG.md).
- Keep modules small and beginner-understandable. Use clear types, input validation, explicit error states, and configuration for sampling windows and graph edges. Preserve compatible existing implementations; document conflicts before replacing working code.
- Keep the protocol and API schemas aligned with [data contract](docs/DATA_CONTRACT.md). Update specifications, decisions, test plan, and README when behavior or architecture changes. Label proposals and planned tests as such until implemented or executed.
- Add meaningful Pytest and frontend tests for implemented behavior. Record actual commands and outcomes; never claim unrun tests passed. Check edge cases for missing, invalid, stale, and disconnected inputs.
- Before editing, inspect status and existing files. Never delete, reset, discard, overwrite, commit, or push unrelated work without an explicit task. Do not change Git remotes or expose secrets.
- Preserve `SIMULATED`, `REPLAYED`, and `LIVE_HARDWARE` provenance on every reading and derivative. Never present simulated values as physical measurements. Invalid, stale, unavailable, or insufficient data must not silently become `NORMAL`.
- Use an independently and correctly rated low-voltage motor supply and suitable driver/isolation as required by the hardware design. Never power the motor from ESP32 GPIO, laptop USB, or breadboard supply rails. Verify wiring and pinouts against actual hardware documentation before connecting; do not intentionally damage the motor.

## Repository navigation
The workspace contains `backend/` (FastAPI scaffold and tests), `frontend/` (React/TypeScript/Vite/Tailwind scaffold), `docs/`, `README.md`, and `.gitignore`. See [README](README.md) for verified development commands and [architecture](docs/ARCHITECTURE.md) for implemented versus proposed modules.
