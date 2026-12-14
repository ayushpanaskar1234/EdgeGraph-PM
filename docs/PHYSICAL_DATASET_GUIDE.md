# Physical dataset collection guide (TASK-010C.1)

## TASK-010C.2 update

Since TASK-010C.1, the user has saved four confirmed powered motor sessions. They report a 3–6 V motor held firmly in one stable position, operating normally without load, with ADXL345 and NTC on its casing and a motor supply independent of ESP32 USB. These are user-reported observations; motor current rating, measured supply voltage, switch/driver rating and repeatable fixed mounting remain unverified. Temperature calibration remains unverified. The nine-feature vibration extractor found 166 training and 77 held-out `STEADY_RUNNING` windows, short of the original 300/100 targets by 134/23. With explicit user authorization, these were used for a separately labelled **experimental offline** vibration model. The calibrated ten-feature export rules and live physical inference remain unchanged. Do not repeat powered experiments until electrical compatibility and secure mounting are checked. See [TASK-010C.2 task log](TASK_LOG.md).

## Status at TASK-010C.1

Software annotation, review export, guarded training export, and session split preparation are implemented. **No powered motor experiment or temperature calibration was performed.** The existing five-minute stationary sensor recording has 272 READY review windows and zero approved running-training windows. The motor rating/current, battery and switch compatibility, secure mounting, insulated wiring and reference thermometer comparison must be checked before powered sessions. Do not power the motor from ESP32 GPIO, laptop USB, or breadboard rails. Stop immediately if hardware, batteries or wires become unusually hot, damaged or unstable. Do not stall, obstruct, overload or deliberately unbalance the motor.

Current thermistor math assumes a 10 kΩ nominal NTC at 25 °C, Beta 3950, 10 kΩ fixed resistor, and nominal 3.3 V. The fixed resistor has not been independently measured. Physical temperature thresholds remain unconfigured, and the synthetic Isolation Forest cannot score physical data.

## Firmware and application

The latest source compiled in Arduino IDE 2.3.11 as **ESP32 Dev Module**, but was not flashed. For a later user-authorized flash, check the actual board/port and wiring, close Serial Monitor and any app holding COM3, open `firmware/esp32_edgegraph_pm/esp32_edgegraph_pm.ino` in Arduino IDE, select **ESP32 Dev Module** and the verified COM port, click **Verify**, then click **Upload**. Confirm upload success and a valid periodic `device_info` with firmware `0.2.0`, ADXL345 and NTC flags before collecting data. This procedure is planned, not an action performed in TASK-010C.1.

From the repository root, run `& .\scripts\start.ps1` (or use separate backend and frontend terminals as described in [README](../README.md)). Open `http://127.0.0.1:5173/`, stop simulation, close Arduino Serial Monitor, then in **System Settings** select COM3 at 115200 and connect. Wait for device identification and both fresh streams. The physical collection panel shows the current session ID, connection, user state, duration, vibration/temperature counts, READY/invalid features, eligible count, effective rate and calibration. Disconnecting preserves saved SQLite history.

## Manual state labelling and independent sessions

The default state is `UNKNOWN`. Select an observed state and click **Save state annotation**: `MOTOR_OFF`, `STARTUP`, `STEADY_RUNNING`, `SHUTDOWN`, or `MANUAL_TEST`. Save a new annotation promptly at each observed transition. The recorded boundary uses the next device timestamp, so earlier windows are not retroactively labelled. A window crossing any transition is excluded from running training data. `MOTOR_OFF` is a label, not an automatically inferred fault.

For a normal running recording, annotate `STEADY_RUNNING` during the observed run. You may describe the actual stable normal conditions and sensor mounting and click **Confirm candidate normal session** after shutdown or hardware disconnection. After a backend restart, paste the saved physical session ID into **Review saved physical session ID** and click **Load session** first. Confirmation requires a persisted `STEADY_RUNNING` annotation somewhere in that session; the final state may be `MOTOR_OFF`. It does not change annotation timestamps or bypass calibration, firmware, quality or transition checks. To collect independent sessions, disconnect and reconnect between sessions. Never reuse stationary, startup, shutdown, or manual-test windows as steady-running training data.

The following is a **proposed** plan, subject to the verified motor duty cycle: A motor off for about 60 s; B, C, D independent normal steady-running sessions for about 120 s each; E independent normal evaluation session for about 120 s. Actual durations may need to be shorter. Manually operate a suitable separate motor switch only after electrical compatibility, mounting, sensor attachment and insulation have been verified. The dashboard has no motor control. Record the real session IDs, firmware/boot IDs, mounting and operating conditions. Stop immediately if operation is abnormal or unsafe.

## Temperature comparison

At multiple stable, safe temperatures, place a reference thermometer close to the NTC and allow both to equilibrate. Record instrument identity, placement, ambient/contact conditions, time and the actual reference value. With a fresh physical temperature reading, submit a reference via `POST /api/physical/reference`, for example in PowerShell:

```powershell
$body = @{session_id='<actual-session-id>'; reference_temp_c=<actual-reading>; instrument='<actual-instrument>'; note='<placement-and-stabilization>'} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8000/api/physical/reference -Method Post -ContentType application/json -Body $body
```

Replace every placeholder with an actual observation. This stores the simultaneous sensor reading but does not adjust firmware temperature. Measure the fixed resistor with a multimeter if available. After at least two real comparisons, inspect differences and uncertainty; only then, if justified, submit `POST /api/physical/calibration` with `session_id`, `confirm_reference_comparison: true`, a documented `method` of at least 20 characters, and `measured_fixed_resistor_ohms`. Do not mark calibration verified just because readings look plausible. No reference data or resistor measurement were provided in this task.

## Exports and quality review

Generated files under `backend/data/` are ignored by Git. Make a JSON selection file such as `backend/data/physical-selection.json` containing `{"sessions":{"<actual-session-id>":{}}}`. For a strict running export, from `backend/` run:

```powershell
.\.venv\Scripts\python.exe scripts\export_physical_features.py --database data\edgegraph.db --metadata data\physical-selection.json --output data\physical-training.csv --mode training
```

This mode uses **persisted** session metadata and annotations, not user supplied labels in the selection file. It requires `LIVE_HARDWARE`, schema version 1, ordered ten features, READY/fresh/valid sampling, no state transition, `STEADY_RUNNING`, confirmed candidate normal, verified calibration, documented mounting and compatible firmware `0.2.0` with NTC. It refuses an empty approved export. The CSV contains session, machine, source, firmware, timestamps, operating state, rate, quality, calibration, normal confirmation and the exact existing ten-feature order. The JSON sidecar contains rejection reasons, missing values, per-feature min/max/mean/population standard deviation, session metadata and calibration limitations. Check the summary before using data later; no model is trained here.

For explicitly **uncalibrated review only**, use `--mode review` (default) with the existing per-session metadata format in [calibration plan](PHYSICAL_CALIBRATION_PLAN.md). Keep review CSVs separate from approved training CSVs. The old stationary CSV is review only. Synthetic or replay sessions are rejected in both modes.

## Whole-session split and readiness

For a read-only readiness report on any schema 2 database, run `.\.venv\Scripts\python.exe scripts\physical_readiness.py --database data\edgegraph.db` from `backend/`. Add the same `--train-session` and `--evaluation-session` IDs when actual recordings exist. A schema 1 database must first be backed up and migrated by starting the current backend.

After a nonempty strict training export exists, assign whole independent sessions explicitly:

```powershell
.\.venv\Scripts\python.exe scripts\prepare_physical_split.py --dataset data\physical-training.csv --train-session <B-id> --train-session <C-id> --train-session <D-id> --evaluation-session <E-id> --output data\physical-split.json
```

The tool rejects overlap, duplicate or ineligible session IDs. Its manifest records exact IDs and counts and a readiness assessment. Provisional academic targets are at least three independent training sessions, one independent evaluation session, 300/100 eligible windows, consistent mounting/configuration, verified normal operation, and documented calibration. These counts do not establish industrial reliability or model accuracy. The 2026-12-12 TASK-010C.2 update above supersedes the earlier zero-running-window readiness snapshot.
