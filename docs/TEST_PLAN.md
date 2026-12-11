# Test plan

## TASK-009 verification scope

Focused tests cover bounded synthetic catch-up and visible gaps, unique validated temperature samples, 40/38 °C hysteresis, stale/missing/session reset behavior, and physical-source threshold incompatibility. Existing backend and frontend suites remain regression gates. Browser verification should check advisory state, all seven pages, shared session continuity and disconnection behavior. End-to-end API verification uses isolated SQLite files and the existing trained synthetic model; no physical hardware is claimed. See the TASK-009 task log for executed results and benchmark conditions.

**Executed:** Backend `pytest -q`: 45 passed, one existing Starlette/httpx warning. Frontend `npm run test`: 24 passed; `npm run typecheck` and `npm run build` passed; backend `pip check` found no broken requirements. A 30-second integrated `TestClient` run on an isolated SQLite file covered normal FFT/inference, genuine abnormal event and graph impact, real resolution, elevated-temperature warning with normal ML classification and no graph impact, stopped history, and backend restart. A 300.77-second synthetic run with dashboard-equivalent polling and scenario changes covered sustained operation. Browser use was attempted, but its in-app browser could not reach localhost; visual browser verification is **NOT EXECUTED** for TASK-009. A separate physical hardware test remains required in TASK-010.

| End-to-end case | Status | Observed result |
|---|---|---|
| A Normal | PASS | READY FFT, NORMAL model result, below-threshold rule, persisted readings. |
| B Abnormal vibration | PASS | Actual ANOMALY predictions, CONFIRMED event, ACTIVE graph impact and saved snapshots. |
| C Return normal | PASS | Actual NORMAL predictions resolved event; graph returned to no active impact. |
| D Elevated temperature | PASS | Rule WARNING after configured synthetic ramp; ML remained NORMAL and graph had no active impact; cleared on return to normal. |
| E Stop/restart acquisition | PASS | Stop became inactive; duplicate start kept one session; restart/session isolation covered by tests. |
| F Database history | PASS | Saved session had 3,002 vibration, 31 temperature, 29 feature and 23 inference records, one event and two impact snapshots. |
| G Backend restart | PASS | Saved history remained; current condition `NOT_EVALUATED`, acquisition `STOPPED`. |
| H Replay | NOT EXECUTED | Deferred; source remains unsupported. |
| I Failure states | PASS | Missing/incompatible model, database failure, invalid/stale inputs are covered by isolated backend regression tests; no current NORMAL fallback. |
| J Frontend navigation | PARTIAL | Existing 22 dashboard tests and two new advisory tests passed; a fresh visual browser run could not connect to localhost. |

Baseline 18-second normal runs at a 100 Hz target: without polling 92.16 Hz, 13/17 READY, 3 invalid; dashboard-equivalent polling 91.56 Hz, 16/18 READY, 1 invalid. After bounded synthetic-grid delivery: without polling 100 Hz generated source-time rate, 16/17 READY, no invalid; with equivalent polling 100 Hz generated rate, 17/18 READY, no invalid. These short comparisons do not establish statistically general performance or physical acquisition timing. The 300.77-second run accepted 30,206 records at its observation point, with 250/273 READY, 18 invalid, 250 real inferences, maximum queue depth 31, and zero failed/dropped writes. After graceful shutdown SQLite held 30,208 readings, 274 windows and 251 inferences; the small count difference reflects records accepted after the observation point.


**Status:** The table is the full-project plan. TASK-002 through TASK-006 executed the subsets described below; serial, database and hardware checks remain planned. Record actual commands and outcomes in [task log](TASK_LOG.md).

| Area | Planned checks |
|---|---|
| Simulator | Normal/anomalous patterns, reproducible seeds, time order, `SIMULATED` provenance and stop/start sessions. |
| Data validation | Supported version/types, required fields, finite numbers, units/bounds, unknown IDs, malformed/oversize JSON and rejection reasons. |
| Serial parsing | One-line framing, partial lines, interleaved independent message types, duplicates, rollover/restart, reconnection and `LIVE_HARDWARE` provenance. |
| Missing/stale data | Missing temperature, incomplete windows, stale readings, disconnected source, source switch; none may silently produce `NORMAL`. |
| FFT and features | Known sine frequency, DC/gravity removal, window length/resolution, nonuniform timing, insufficient samples, RMS/mean/std/peak-to-peak and temperature trend. |
| Isolation Forest | Train on normal windows, fixed feature ordering/preprocessing, model save/load, synthetic label, anomaly score direction, incompatible/missing features and no unsupported diagnosis. |
| BFS and DFS | Expected order/reachability on configured directed example graph, cycles and disconnected nodes. |
| Risk propagation | Downstream-only potential impact, rule version, physical/virtual labels and no confirmed-failure implication. |
| Database | Foreign keys, indexes, session/source persistence, CRUD, retention and bounded history. |
| REST APIs | Endpoint schemas, health/status distinctions, IDs/ranges/limit validation, pagination, source transitions, 4xx/503 errors. |
| Frontend integration | All required panels, labelled source and physical status, loading/empty/error/disconnected states, no fabricated readings or health percentages. |
| Hardware disconnection | Cable removal/reconnect, serial errors, device reboot, stale status, session boundaries and no false normal state; run only with safely wired actual hardware. |

Use Pytest for backend units/integration and suitable frontend component/integration tests. Hardware checks are manual or hardware-assisted and must not be reported as passed before observation.

## Executed in TASK-002
Backend Pytest health/root checks: 2 passed. Frontend Vitest API-client checks: 2 passed. TypeScript typecheck and production build passed. Live local API health, docs, and CORS checks passed. Browser checks observed connected, disconnected, and retry recovery. These checks cover only the scaffold, not the planned monitoring tests above.

## Executed in TASK-003
Backend Pytest: 13 passed, covering valid/invalid sensor records, finite/range checks, seeded synthesis, abnormal vibration spread, temperature trend, bounded session history and copy protection, freshness, API start/stop/scenario behavior, rejection of unimplemented sources, history bounds, empty latest and lifespan cleanup. `pip check` found no broken requirements. Frontend Vitest: 6 passed, including control/API calls, simulated/historical labels, missing readings and disconnected state. TypeScript typecheck and production build passed. Browser exercised initial empty state, all three scenarios, changing readings and counts, stop/historical state, new session on restart, and backend disconnection. One observed 200-record vibration history represented about 79 records/s; this is a single synthetic observation, not a guaranteed cadence or hardware result.

## Executed in TASK-004

Backend Pytest: 20 passed with one pre-existing Starlette/httpx TestClient deprecation warning; `pip check` found no broken requirements. Tests cover source-time window completeness, session/source isolation, scenario transitions, duplicate/backward timestamps, effective rate, uniform/moderate/invalid timing, numerical feature definitions, FFT peaks/amplitude/DC/Nyquist/constant signals, temperature alignment/trend, API states/history bounds and obsolete in-flight result rejection. Frontend Vitest: 9 passed, including FFT axis/state, actual feature/rate/warning display, missing-feature display, prior simulator controls and disconnection. TypeScript typecheck and production build passed. Local synthetic API verification observed normal and abnormal ready windows, observed rates, RMS and 30 Hz amplitude increases, positive temperature trend, historical stop and a new session on restart. Browser rendered real vibration, temperature and FFT Plotly charts, and showed an invalid-sampling warning when the scheduler created a large gap. Physical hardware performance and ML behavior remain untested.

## Executed in TASK-005

Backend Pytest: 25 passed with the existing Starlette/httpx TestClient deprecation warning. Tests cover reproducible normal-only offline windows and feature validation, actual training and independent evaluation, model save/load and missing/incompatible/corrupt artifacts, real model API inference, signed score/raw prediction mapping, two-anomaly confirmation, duplicate suppression, invalid-window counter reset, three-normal resolution, session isolation, missing-model API states and existing routes. Frontend Vitest: 11 passed, including actual signed score and history-chart inputs, synthetic provenance, metadata, event display, normal/anomaly/unavailable/historical states and existing controls/disconnection. TypeScript typecheck, production build and `pip check` pass. Live synthetic verification confirms model READY, normal and abnormal classifications, event confirmation and resolution, elevated short-run normal predictions, stopped historical result and new-session separation. Browser shows actual AI panels and score plot. Physical motor calibration, serial input, persistent alert storage and real-world detection performance remain deferred.

## Executed in TASK-006

Backend Pytest: 36 passed with one existing Starlette/httpx warning. New tests cover five-node configuration, invalid IDs/weights/duplicates/cycles, deterministic BFS/DFS and distances, converging maximum-product paths, zero-weight/unreachable nodes, pending/active/recovering/resolved/stale/new-session event gating, virtual `NOT_MONITORED` condition and graph APIs. `pip check` found no broken requirements. Frontend Vitest: 14 passed, including backend-fed node/edge/impact rendering, virtual-machine labels, BFS/DFS controls and no-active/unavailable states. TypeScript typecheck and production build passed. Browser rendered a five-node Cytoscape DAG, selected M04 details, verified BFS/DFS orders, saw normal/no-active-impact, a genuine confirmed event with indices 0.800/0.600/0.560/0.504, resolution clearing impact, unavailable impact on stop, new-session isolation and disconnection. Live source timing was irregular and FFT resampling was visible. Physical hardware, durable storage and industrial validation remain deferred.

## Executed in TASK-007

Backend Pytest: 41 passed with one existing Starlette/httpx warning. Isolated temporary SQLite tests cover schema/graph seed, idempotence, foreign keys/WAL, ordered batch insert and deduplication, event/impact updates and history routes, queue overflow and rollback visibility, interrupted session/active event restart reconciliation, and actual TestClient simulation history across app restart. Frontend Vitest: 17 passed, including status, saved session/chart values, degraded state, event impact and earlier live behavior. TypeScript typecheck, production build and `pip check` passed; the build still reports large chunks. Browser used a separate ignored verification database: confirmed a genuine anomaly event and resolution, saved impact snapshots, historical charts and source labels, and persistence after backend restart with current condition NOT_EVALUATED. A second session showed 426 saved sensor records in six batches, with zero pending, failed or dropped at stop. Full hardware validation, sustained throughput/retention, abrupt power loss, and a statistically useful comparison with persistence disabled remain deferred.

## Executed in TASK-008

Backend `.\.venv\Scripts\python.exe -m pytest -q`: 41 passed with the existing Starlette/httpx warning; `pip check` found no broken requirements. Frontend `npm run typecheck`, `npm run test` (22 passed), and `npm run build` passed. New shell tests exercise all seven routes without acquisition calls, reject an old-session reading, verify source availability/settings, route-specific FFT requests, mobile navigation and pending-action deduplication. Existing controls, chart, AI, graph and persistence tests remain active. Browser verification used an isolated SQLite file and the existing synthetic model. All routes opened with one unchanged session ID during navigation; actual sensor charts, FFT/feature table, model metadata, BFS/DFS, machine selection, zoom/fit, current impact and saved impact snapshots were observed. One long run had invalid sampling during the abnormal scenario and no event; a second abnormal run produced a genuine negative score and ACTIVE event, then RESOLVED after normal predictions. Backend stop/restart showed disconnection, cleared live values, recovery and retained saved history. Responsive checks at 1366×768, 1920×1080, 768×1024 and 390×844 showed no document-width overflow; mobile menu and graph controls worked. Browser screenshots were viewed in the verification session but no local screenshot files were exported by the browser tool. Sustained load, hardware and automated visual regression remain unverified.
## TASK-010A verification

Executed: bounded parser and malformed-frame recovery; timestamp rollover, duplicate/backward and boot change; fake serial transport through common ingestion, FFT, model incompatibility, advisory restriction and SQLite persistence; source conflict/open failure; frontend port/connect/disconnect controls. See [task log](TASK_LOG.md) for actual commands and counts. Planned for TASK-010B, not executed: compile and flash on the exact identified ESP32, inspect physical wiring, measure unique sample cadence and serial loss at load, validate temperature conversion, disconnect/reconnect and 32-bit rollover behavior using real hardware, confirm sensor axis/calibration and safe supply isolation. No software test is physical proof.
