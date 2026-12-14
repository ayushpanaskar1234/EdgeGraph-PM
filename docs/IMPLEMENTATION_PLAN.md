# Implementation plan

The 24-hour sum is an ambitious planning target, not a guarantee. Each phase requires explicit assignment. Later phases may be refined after repository and hardware findings. [Task log](TASK_LOG.md) records actual progress; [test plan](TEST_PLAN.md) distinguishes planned tests from executed tests.

| Order | Phase | Budget | Dependencies | Acceptance and verification |
|---|---|---:|---|---|
| 1 | Repository inspection and documentation | 1h | None | Inspect workspace/Git; create coherent knowledge base; check links and status. |
| 2 | Backend/frontend scaffolding | 2h | 1 | Minimal FastAPI and React/TypeScript/Vite structure; dependency manifests and smoke checks. |
| 3 | Simulator and ingestion | 3h | 2, protocol | Source-labelled simulation and shared validated ingestion; test parser, source switching, invalid/missing data. |
| 4 | Signal processing | 2h | 3 | Configurable windows and features/FFT with quality reasons; test known signals, jitter, incomplete windows. |
| 5 | Isolation Forest | 2h | 4 | Normal-only training, identical persisted preprocessing/order, score and honest states; test save/load and invalid features. |
| 6 | Graph algorithms | 2h | 2, 5 | Configurable directed graph, BFS/DFS and potential risk rules; test expected reachability and no false failure claims. |
| 7 | Database and API | 3h | 3–6 | SQLite persistence and documented bounded API; test CRUD, history bounds, validation and error states. |
| 8 | React dashboard | 4h | 7 | Required responsive panels and provenance/physical labels; test loading, empty, error, disconnected and data rendering. |
| 9 | Integration and testing | 2h | 3–8 | End-to-end simulation path and test suite; correct defects found, record actual outcomes. |
| 10A | Firmware and serial software preparation | 3h target | 3, 9 | ESP32 sketch, bounded PySerial source, explicit connection API/UI, fake-transport tests; physical build and measurements remain unverified. |
| 10B.1 | Manual firmware compilation record | Reported | 10A, Arduino IDE | User reported a successful Verify/Compile with ESP32 Dev Module; record build and memory figures without claiming upload or physical verification. |
| 10B | Physical assembly and verification | To plan | 10A, 10B.1, actual parts | Verify exact wiring and board identity, upload only to an identified board when separately authorized, and measure actual cadence, loss, disconnect and restart behavior. Requires separate assignment. |

## Mandatory MVP priority
First deliver a truthful simulation path through common validation, features, a clearly labelled synthetic demonstration model, dependency impact, local API/database and dashboard. Preserve `SIMULATED` provenance through every stage. Then complete replay and live hardware support with measured behavior and the same interface. Do not present demonstration data or model performance as physical evidence.

Each phase ends with relevant tests, documentation updates, and an actual task-log entry. No phase is automatically authorized by completion of the previous one.
