# EdgeGraph-PM software demonstration

This is a local **synthetic** academic demonstration. M01 represents a future physical motor; its current readings are generated. M02–M05 are virtual dependency nodes. A model classification, temperature advisory, and graph impact are distinct results.

1. From the repository root run `& .\scripts\setup.ps1`, then `& .\scripts\start.ps1`. Open `http://127.0.0.1:5173/`. If model files are absent, run `& .\scripts\train-model.ps1` before starting. The launcher checks readiness and reports the dashboard URL.
2. On **Overview**, explain source, session, model, database, and graph states. The API health indicator establishes reachability only.
3. Choose **Normal** and **Start Simulation**. One session ID appears. This proves the shared control can start one synthetic acquisition, not a physical motor measurement.
4. Visit **Live Monitoring**. X/Y/Z vibration and temperature update independently with `SIMULATED` provenance. Inspect accepted/rejected counts and target versus observed source-time rate.
5. After a complete two-second window, visit **Signal Analysis**. Show the measured-window sampling quality, FFT, Nyquist limit, and ten-feature preparation. Invalid or incomplete windows show a reason and no valid current spectrum.
6. Visit **AI Diagnostics**. Show the actual Isolation Forest classification and signed decision-function score. A positive score is an inlier; a negative score is an outlier. It is not a failure probability or named fault diagnosis.
7. Choose **Abnormal Vibration**. Wait for eligible feature windows and actual model inferences. Two consecutive anomalous predictions are required for a confirmed event; the scenario selection itself proves nothing about the model.
8. Once an event is confirmed, open **Machine Network**. Show the M01 source and potential downstream indices. These are configured dependency weights, not measured physical damage or risk probabilities.
9. Run **BFS** and **DFS** from M01. Their traversal order demonstrates different graph walks over the same directed example topology.
10. Return to **Normal**. Three eligible normal predictions resolve a confirmed event. Active impact clears after resolution or becomes unavailable when acquisition stops.
11. Choose **Elevated Temperature**. The synthetic temperature ramps slowly. At 40 °C the independent rule reports `WARNING`; it clears below 38 °C. This demonstration threshold is not a verified motor operating limit. The Isolation Forest result stays independent, and the rule alone does not activate graph propagation.
12. Stop acquisition and open **Alerts & History**. Inspect the completed saved session, accepted readings, feature windows, model inferences, anomaly event, and graph snapshots. History inspection does not restart acquisition or set a current condition.
13. Replay of a saved session is deferred. `REPLAYED` is a reserved source identifier, not an operational button.
14. Stop services with `& .\scripts\stop.ps1`. Restart with `& .\scripts\start.ps1`. The saved SQLite history remains, while current acquisition and model condition begin unavailable.

## Troubleshooting

| Symptom | Check |
|---|---|
| Backend does not start | Run `& .\scripts\setup.ps1`; inspect `.run/backend.err.log`; confirm port 8000 is free. |
| Frontend does not start | Check Node/npm and `frontend/node_modules`; inspect `.run/frontend.err.log`; confirm port 5173 is free. |
| Model says `NOT_TRAINED` or `LOAD_ERROR` | Regenerate trusted local synthetic artifacts with `& .\scripts\train-model.ps1`, then restart the backend. |
| Database unavailable or degraded | Inspect System Settings and `.run/backend.err.log`; check path/permissions and free space. Live data may continue while saved history is incomplete. |
| FFT has insufficient or invalid samples | Wait for a complete single-scenario window. Check sampling quality and source gaps; do not weaken validation. |
| No anomaly event | Inspect actual model result and window eligibility. Two consecutive anomalous inferences are needed; synthetic scenarios do not guarantee an alert. |
| Dashboard disconnected | Check backend health at `http://127.0.0.1:8000/api/health`, then use Retry connection in System Settings. |

For manual startup when the launcher cannot be used, run backend `& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000` and frontend `npm run dev` in separate terminals. Stop each with Ctrl+C. Do not use the launcher stop script for manually started processes.
## USB serial preparation (TASK-010A)

System Settings can list detected COM ports and explicitly connect one while simulation is stopped. With no verified device attached, leave the source disconnected and use the synthetic demonstration. The prepared firmware and protocol are in [firmware README](../firmware/esp32_edgegraph_pm/README.md) and [serial protocol](SERIAL_PROTOCOL.md). The dashboard must show `LIVE_HARDWARE` provenance for actual serial records and no physical model classification. A fake transport is available only in automated tests. A COM port listing does not validate sensor wiring or identify an ESP32; physical demonstration awaits TASK-010B.
