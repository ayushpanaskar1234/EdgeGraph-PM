# Physical calibration and data collection plan

TASK-010C.1 adds persisted reference comparisons: `POST /api/physical/reference` records a fresh sensor reading, user supplied thermometer reading, instrument and timestamp. It does not change temperature or enable thresholds. After at least two actual comparisons and a measured fixed-resistor value, `/api/physical/calibration` requires an explicit documented review to mark a session `VERIFIED`. No such measurements or review have occurred. Nominal thermistor values remain assumed: 10 kΩ at 25 °C, Beta 3950, 10 kΩ fixed resistor and nominal 3.3 V divider supply. See [dataset guide](PHYSICAL_DATASET_GUIDE.md).

This is preparation, not a calibrated physical model. The synthetic Isolation Forest and 40/38 °C demonstration advisory cannot classify or set limits for `LIVE_HARDWARE` readings. The NTC uses assumed 10 kΩ nominal resistance and Beta 3950; compare it with a reference thermometer at multiple stable temperatures before treating absolute temperature as calibrated. Record reference instrument, placement, ambient temperature, stabilization time, raw NTC display, difference, and uncertainty. Do not change Beta or thresholds from one unverified comparison.

## Controlled sessions

Use a new acquisition session for each operating condition. Record session ID, boot ID, firmware version, machine ID, ADXL345 mounting and axis orientation, NTC contact and insulation, 10 kΩ fixed resistor, divider supply, nominal resistance and Beta assumptions, calibration status, motor and supply ratings, mounting, ambient conditions, and observed RPM/load if independently measured. Do not infer RPM from an aliased FFT peak. Keep stationary, startup, steady running, and shutdown labels distinct. The stationary session is useful for noise and baseline checks; it is not steady-running training data.

1. **EXP-01, stationary motor off:** With motor disconnected from power and sensors safely fixed to the stationary casing, release COM3, connect at 115200, wait for identified firmware and fresh streams, then record at least five minutes. Check independent freshness, temperature stability, sample intervals, FFT quality, and persistence. Stop and save the session ID.
2. **EXP-02, normal unloaded running:** **NOT EXECUTED.** First confirm motor rated voltage and current, compatible independent battery supply and switch or driver, secure mounting, insulated wiring, and sensor retention. Manually start a separate session; use a suitable manual switch to power the motor. Keep clear of moving parts. Record actual voltage/current and independently measured speed, if available. Never power through ESP32 GPIO, laptop USB, or breadboard rails.
3. **EXP-03, switched off after running:** **NOT EXECUTED.** In a separate labeled session, manually turn off the motor and record the decay without treating motor-off as a fault label.
4. **EXP-04, repeated normal running:** **NOT EXECUTED.** Repeat EXP-02 as a distinct session to test reproducibility and reserve whole sessions for independent evaluation.
5. **EXP-05, NTC/reference comparison:** **NOT EXECUTED.** With safe stationary wiring, compare NTC readings against a known reference thermometer after thermal equilibrium at several safe temperatures; record both timestamps and contact conditions. Do not intentionally overheat the motor.

Do not obstruct, stall, overload, deliberately unbalance, or overheat the motor. Motor ratings, actual supply voltage with the partly populated four-cell holder, manual switch, mounting, and wiring remain unverified. The user reports three Eveready Ultima 1.5 V AA alkaline cells installed in a four-cell series holder with one slot empty; available terminal voltage/current and whether the circuit is closed must be measured rather than inferred. The user reports an independent motor circuit and plans to mount the ADXL345 and NTC on an insulated stationary casing; these are plans, not inspected wiring.

## Export for review and future training

`backend/scripts/export_physical_features.py` reads persisted physical feature windows and writes a CSV plus JSON metadata sidecar. It requires an explicit metadata file keyed by actual session ID. Each session needs `firmware_version`, `temperature_sensor`, `calibration_status`, `operating_state`, and `sensor_config`. Record actual boot ID, mounting, resistor and NTC assumptions inside `sensor_config` where known; mark unknown values as such, never invent them. Example:

```json
{"sessions":{"<actual-session-id>":{"firmware_version":"0.2.0","temperature_sensor":"NTC_THERMISTOR","calibration_status":"UNCALIBRATED","operating_state":"STATIONARY","sensor_config":{"machine_id":"M01","boot_id":"<observed-boot-id>","r_fixed_ohm":10000,"r_nominal_ohm":"ASSUMED_10000","beta":"ASSUMED_3950","vibration_target_hz":50,"temperature_target_hz":1}}}}
```

From `backend/`, after writing the metadata file:

```powershell
.\.venv\Scripts\python.exe scripts\export_physical_features.py --database data\edgegraph.db --metadata data\physical-session-metadata.json --output data\physical-stationary-features.csv
```

Use the database path that actually contains the session. The export refuses synthetic sessions, absent metadata, mixed operating states, and existing output files. It includes session ID, window/device timestamps, UTC processing timestamp, source, schema version, quality, observed and target sampling rates, sample count, temperature freshness, and the ordered ten model features. It excludes non-ready, incomplete, stale-temperature, invalid-quality, and incompatible windows. The sidecar preserves per-session provenance and exclusion counts. It does **not** train a model or claim that exported windows are calibrated. Keep stationary, running, startup and shutdown CSVs separate. For future model work, split whole steady-running sessions between training and held-out evaluation; do not split overlapping windows randomly. Version any later physical model with exact feature schema, sensor mounting, firmware, calibration and acquisition settings. Review false alerts and missed detections against independently observed conditions before enabling physical inference or advisory thresholds.

At approximately 50 Hz, the Nyquist limit is approximately 25 Hz; a high-speed motor or its harmonics may exceed this. Aliasing can make a higher frequency appear below 25 Hz. The ADXL345 is configured internally at 200 Hz but application transmission is 50 Hz, and no verified anti-alias filter is documented. Do not interpret higher frequencies as measured reliably or raise sample rate without testing the whole sensor, serial, processing and storage path. Higher-rate acquisition or filtering is future work.
