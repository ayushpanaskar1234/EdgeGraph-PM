# Project specification

**TASK-009 implementation note:** The local synthetic software now uses a bounded generated source-time grid, retains actual host receipt times, exposes an independent synthetic temperature advisory, and provides Windows launch scripts. The original multi-source objective is not yet fully met: replay and USB serial hardware remain unimplemented. No physical motor threshold, fault accuracy, or industrial reliability has been validated.


## Background and problem
Machine faults can affect dependent equipment, but raw sensor readings alone do not explain which downstream units may warrant inspection. EdgeGraph-PM is a local, educational demonstration that observes a single motor and links condition changes to a directed dependency graph. It is not an industrial safety or predictive-maintenance product.

## Objectives and version 1 scope
1. Ingest independently timed vibration and temperature readings from `SIMULATED`, `REPLAYED`, or `LIVE_HARDWARE` with source and session provenance.
2. Validate data, form configurable 1–2 second vibration windows, and compute interpretable features and an FFT spectrum when data quality permits.
3. Train an Isolation Forest on normal feature windows and display an anomaly score and condition, with synthetic demonstration models clearly labelled.
4. Traverse a configurable directed graph using BFS and DFS and show potential downstream dependency impact.
5. Persist records locally and present current condition, trends, alerts, data quality, and connection status in a responsive dashboard.

## Functional requirements
- Support source selection and start/stop for simulation; replay and serial ingestion share the normalized pipeline. Never merge sources without provenance.
- Validate versioned JSON-lines sensor messages. Handle vibration and temperature independently and preserve device and host timestamps.
- Compute mean, standard deviation, RMS, peak-to-peak amplitude, dominant frequency, temperature, and temperature trend only when sufficient valid data exists. Record window quality and reasons for omitted values.
- Use identical feature ordering and preprocessing in training and inference; persist the fitted pipeline and model with Joblib. Unknown, insufficient, stale, invalid, or disconnected readings cannot imply `NORMAL`.
- Represent M01 Physical Motor, M02 Virtual Pump, M03 Virtual Fan, M04 Virtual Conveyor, and M05 Virtual Production Unit. Show directed example edges and explain virtual impact as potential risk.
- Expose health, status, machine, history, alert, graph, model, and source-control APIs described in [architecture](ARCHITECTURE.md). Bound history queries.
- Dashboard sections: system overview, live vibration and temperature, FFT, anomaly status, features, interactive graph, alerts/history, suggested inspection actions, and source/connection status. Include loading, empty, error, and disconnected states.

## Non-functional requirements
- Local laptop deployment and understandable modular code; explicit validation and actionable error reporting.
- Clear provenance, units, timestamps, model origin, and physical/virtual labels throughout storage, API, and UI.
- Bounded data retrieval and configurable retention/performance settings. Actual sampling rates and latency targets require hardware measurement.
- Tests for data validation, feature quality, model pipeline, graph behavior, persistence, API, UI, and disconnection. See [test plan](TEST_PLAN.md).
- No credential storage in tracked files; safe hardware wiring and separate rated motor power supply.

## Hardware and software specifications
Planned hardware: ESP32 DevKit V1, ADXL345 three-axis accelerometer, DS18B20 temperature sensor, small low-voltage DC motor, separate correctly rated motor supply, USB serial link. Exact pinout, driver, electrical ratings, mounting, and achievable sample timing must be verified on the actual parts. Never feed the motor from ESP32 GPIO, laptop USB, or breadboard supply rails.

Planned software: Python, FastAPI, Uvicorn, Pydantic, SQLite/SQLAlchemy, NumPy, Pandas, SciPy, scikit-learn Isolation Forest, Joblib, NetworkX, PySerial, ESP32 Arduino Core; React, TypeScript, Vite, Tailwind CSS, Plotly.js, Cytoscape.js; Pytest and appropriate frontend tests. TASK-007 implements synthetic acquisition, signal processing, synthetic-only Isolation Forest inference/events, a configurable read-only five-machine NetworkX DAG, BFS/DFS, rule-based dependency impact, SQLite persistence and bounded saved history, typed APIs, Plotly charts and Cytoscape visualization. Replay, serial hardware and firmware remain planned. The model is applicable only to simulated data; graph weights are example assumptions.

## Mandatory MVP priorities
Source-labelled simulation; shared validation/ingestion; quality-aware features; clearly labelled demonstration anomaly model; graph reachability and potential impact; local API/persistence; dashboard with honest states; tests of critical paths. Replay and live hardware complete the intended version 1 scope after the simulation path is integrated.

## Out of scope and limitations
No exact fault diagnosis, failure probability, remaining useful life, exact failure-time prediction, or accuracy claim without measured evidence. No MQTT, cloud deployment, Docker, PostgreSQL, CNN, LSTM, or XGBoost. One motor is physical; graph peers are virtual and their impact is a rule-based illustration. The system is not a safety controller.

## Acceptance criteria
- All three source modes use a common validated record shape and are unambiguously labelled.
- Invalid, stale, unavailable, or insufficient input yields an explicit non-normal quality/condition state.
- Feature extraction and FFT handle sampling and window quality; results carry units and source/session context.
- Training and inference use the same saved feature pipeline; demonstration versus physically calibrated models are distinct.
- BFS and DFS reach the expected downstream nodes; impact is marked as potential, with physical/virtual type visible.
- Local database and listed API routes support bounded history and explicit errors.
- Dashboard shows required sections and loading/empty/error/disconnected states without fabricated live values or health percentages.
- Relevant automated tests pass when implemented; hardware behavior is reported only after direct verification.
# TASK-010A implementation scope

The local prototype now has prepared `LIVE_HARDWARE` USB serial software for M01: explicit port discovery/connection, versioned JSONL validation, clock/restart handling, shared ingestion and persistent history, plus an ESP32 sketch. This is software preparation and fake-transport verification, not a physical motor measurement or completed hardware integration. The synthetic model and temperature thresholds remain restricted to `SIMULATED`; replay and physical calibration are future work. See [hardware safety](HARDWARE_SETUP.md), [serial protocol](SERIAL_PROTOCOL.md) and [calibration plan](PHYSICAL_CALIBRATION_PLAN.md).
