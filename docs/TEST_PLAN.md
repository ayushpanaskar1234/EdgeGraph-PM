# Test plan

**Status:** The table is the full-project plan. TASK-002 through TASK-004 executed the subsets described below; serial, ML, graph, database and hardware checks remain planned. Record actual commands and outcomes in [task log](TASK_LOG.md).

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
