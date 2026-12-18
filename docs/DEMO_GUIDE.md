# EdgeGraph-PM demonstration guide

## Sign-in before the demonstration

Follow [authentication setup](AUTHENTICATION_SETUP.md), bootstrap or migrate an administrator locally, and sign in on the ADMIN LOGIN tab with the username and password. A verified email OTP on the USER LOGIN tab grants read-only VIEWER access. Never show passwords, OTPs or SMTP credentials in screenshots. Viewers can observe permitted dashboard data and reports; only administrators control acquisition, physical verification, thresholds, and accounts. Existing hardware gates still apply.

## TASK-017 saved-session report demonstration

Start both local services, then open **Overview → Generate Condition Report**. In the dialog select a saved session, optionally choose its source and a date/time range, and download the PDF. The same report control is on **Alerts & History**. The other pages provide their matching CSV export: sensor readings on Live Monitoring, features on Signal Analysis, inference results on AI Diagnostics, dependency impacts on Machine Network, and alerts on Alerts & History. The download uses saved records and does not run the motor. Inspect source and session labels before presenting values. A header-only CSV means that category has no saved rows in the selected session; it is not a failed download. Existing physical session `fd0d03eb-2585-4945-8694-ee40d341aca7` has saved physical readings and features but no saved inference, alert notification or graph impact rows. Its offline historical model assessment elsewhere in the app must not be presented as a saved live inference in this report. Physical temperature remains uncalibrated, and impact indices are potential virtual dependencies rather than failure probabilities.

## TASK-015 notification demonstration

### Manual browser verification after TASK-015.1

1. From the project root, run `& .\scripts\start.ps1`, then open `http://127.0.0.1:5173/` in your browser. Confirm the notification bell appears on Overview and the API shows Connected. Do not connect or power the motor.
2. In **System Settings → Notification settings**, leave desktop alerts off initially. Click **Test notification** and confirm a clearly labelled TEST toast appears. Close it and verify the notification centre still lists it. Click **Test sound**, adjust the volume, then explicitly enable sound if wanted. If you choose to test desktop notices, click **Enable desktop notifications** and inspect the browser permission result; denial must leave in-app notices working.
3. Start the **Normal** simulation. Select **Elevated Temperature** and wait until the configured synthetic warning threshold is actually crossed. Check for one amber toast, a bell count, a persistent banner on Overview and on another page, a timestamp/source/value/threshold, and a warning marker plus warning/clearance lines on the live temperature chart. Close or acknowledge the toast; confirm the banner remains while the warning is active. Change back to **Normal** and wait for a real reading below the clearance threshold. Confirm a green recovery notice and cleared banner.
4. Select **Abnormal Vibration**. Wait for two consecutive eligible anomalous predictions, then check for one confirmed anomaly toast with model ID, signed decision score and affected virtual-machine count. Use **View Diagnostics** and **Machine Network**; confirm that graph nodes show potential impact indices, without claiming measured downstream failure. Return to **Normal** and wait for three eligible normal predictions; confirm the anomaly is resolved and graph impact clears.
5. Open **Alerts & History**, filter notification history by Temperature, Vibration and Graph, then by severity, source and state. Check saved timestamps, source, threshold and duration where available. Reload the page: acknowledged/read UI state should remain in this browser, while old saved alerts must not replay as new sounds or pop-ups. If the WebSocket disconnects, the dashboard should continue receiving new events by polling and reconnect automatically when available.
6. Stop Simulation and run `& .\scripts\stop.ps1`. These steps use synthetic data only. The physical thermal advisory remains uncalibrated, and no powered hardware demonstration is authorized by this guide.

### Interruption versus measured recovery (TASK-015.2)

While a simulated temperature warning is active, stopping the simulation or losing fresh temperature readings ends monitoring with `TEMPERATURE_INTERRUPTED`. The active warning banner changes to a **Monitoring interrupted** banner; the notification centre and Alerts & History show **INTERRUPTED**, and the chart marks the interruption. There is no green recovery notice. A fresh reading below clearance resolves a warning only while that warning is still being monitored.

Similarly, an active vibration anomaly becomes `VIBRATION_ANOMALY_INTERRUPTED` if acquisition stops, data goes stale, or inference becomes unavailable. Its graph update says current potential impact is unavailable. Only three eligible normal predictions produce `VIBRATION_ANOMALY_RESOLVED`. The original event remains in history with status `ENDED` and its termination reason; older saved notification labels are retained as recorded.

Start the backend and frontend, then run the **simulation** in Normal. In System Settings, choose whether to show pop-up notices, enable sound with the checkbox, adjust volume, and use **Test sound** or **Test notification**. Test notices are labelled TEST and are never saved as sensor events. Desktop notifications require a separate click on **Enable desktop notifications**, browser permission, and an open browser; denied permission leaves in-app notices available.

Select Elevated Temperature and wait for the configured synthetic threshold. One amber warning toast and persistent banner should appear, with the measured value and threshold. Close or acknowledge the toast: the banner remains until a genuine clearance reading occurs. Return to Normal and wait for clearance; a green recovery notice appears. Select Abnormal Vibration and wait for two eligible anomalous model predictions; the confirmed alert includes the actual score and potential graph impacts. Open Machine Network to inspect virtual affected nodes and their example impact indices. Return to Normal; three eligible normal predictions resolve the anomaly. Alerts & History shows saved transition records and filters. The notification bell lists recent items and unread count. Browser read/acknowledgement affects display state only.

The physical temperature advisory remains **EXPERIMENTAL — UNCALIBRATED TEMPERATURE**. Its 32 °C / 30 °C example is a demonstration configuration, not a verified motor overheating limit. Physical vibration model results come from handheld normal-only recordings; neither notifications nor graph impact establish fault-detection accuracy or downstream equipment failure. No powered motor operation is needed for this demonstration.

EdgeGraph-PM is a local academic prototype. M01 is the sensor-monitored physical motor; M02–M05 are virtual dependency nodes. Sensor readings, model classifications, temperature advice and graph impact have different meanings. Never describe an impact index as a failure probability or a downstream machine fault.

## Start and stop

From the repository root in PowerShell:

```powershell
& .\scripts\setup.ps1
& .\scripts\start.ps1
```

Open `http://127.0.0.1:5173/`. The launcher starts backend and frontend on localhost and records only its own process IDs. After the presentation:

```powershell
& .\scripts\stop.ps1
```

If the synthetic model is missing, the app still starts and reports `NOT_TRAINED`. For a later synthetic demonstration, run `& .\scripts\train-model.ps1` manually, then restart. This command trains a synthetic model; it does not train or replace the physical model. A fresh clone does not include ignored SQLite data or Joblib artifacts.

Manual fallback uses two terminals: from `backend`, run `& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`; from `frontend`, run `npm run dev`. Stop each with Ctrl+C. Do not use `stop.ps1` for manually started processes.

## Presentation sequence

1. **Project overview:** On Overview, point out the source, session, active model, database state and five-machine network. API health means the service responds; it does not validate sensors. Explain that only M01 is physically measured.
2. **Physical sensor monitoring:** With the motor **off**, close Arduino Serial Monitor. In System Settings, select detected `COM3` at `115200` and click Connect hardware. Wait for periodic device identification; show firmware 0.2.0, ADXL345, NTC thermistor, separate vibration/temperature freshness and acceptance/rejection counts. If COM3 is unavailable or busy, skip this live step and use saved history. Do not operate the motor for this guide.
3. **Vibration and temperature:** On Live Monitoring, show X/Y/Z vibration and independent temperature charts labelled `LIVE_HARDWARE`. Temperature is uncalibrated. The physical collection panel can record an observed `MOTOR_OFF` annotation; it cannot switch the motor. Disconnect in System Settings after viewing.
4. **FFT and features:** On Signal Analysis, show the observed near-50 Hz physical sampling, two-second feature window, FFT spectrum, Nyquist limit, quality state and missing-data reasons. The source and quality labels must remain visible.
5. **Historical physical model:** In AI Diagnostics, show `EXPERIMENTAL_PHYSICAL_VIBRATION`, its nine vibration features, and the saved evaluation session `fd0d03eb-2585-4945-8694-ee40d341aca7`. The current saved assessment is 77 NORMAL and 0 ANOMALY with median score about 0.06707. It is marked `HISTORICAL_OFFLINE`; it is not a current physical prediction or a fault-detection accuracy claim. Live experimental mode stays disabled because motor electrical and mounting checks are incomplete. If the saved database or physical model is absent, explain the unavailable state rather than substituting simulation.
6. **Simulated anomaly detection:** On Overview choose Normal and Start Simulation. In Live Monitoring show `SIMULATED` charts; in Signal Analysis show READY features/FFT; in AI Diagnostics show the synthetic ten-feature model and signed decision score. Change to Abnormal Vibration and wait for **two consecutive eligible anomalous predictions** and a confirmed event. Scenario choice alone does not create an event.
7. **Graph impact and resolution:** On Machine Network, show M01 as the anomaly source and M02–M05 as virtual potentially affected machines. Run BFS and DFS from M01; inspect the weighted example paths. Return to Normal. Three consecutive eligible normal predictions resolve the event and clear current graph impact.
8. **Temperature and saved records:** Select Elevated Temperature. The independent synthetic advisory warns above the configured demonstration threshold; at the default 0.2 °C/s ramp this can take roughly a minute. Its warning does not cause graph impact. Stop Simulation. In Alerts & History, show the saved session, readings, feature windows, inferences, event and impact snapshots. Saved results remain historical after a restart.

## Troubleshooting

| Symptom | Check |
|---|---|
| Backend or dashboard unavailable | Check ports 8000/5173, `.run/backend.err.log` and `.run/frontend.err.log`; run `setup.ps1`. The launcher removes a verified stale state file without stopping unrelated processes. |
| Model `NOT_TRAINED` or `LOAD_ERROR` | Check model files under `backend/data/models/`. Train only the synthetic demonstration model manually if needed; never load an untrusted Joblib file. |
| COM3 busy, no identification, or rejected frames | Close Serial Monitor and other COM3 users. Confirm 115200 baud and wait for the next device-info message. Inspect protocol rejection counts; do not weaken validation. |
| Physical charts or FFT unavailable | Check both sensor freshness states, source, sampling quality and complete window. Disconnect/reconnect only after the port is released. |
| Historical physical assessment unavailable | Check that the four saved sessions and the separate physical model artifact are present. Live mode must remain disabled. |
| No synthetic event | Check the actual signed predictions and window eligibility. Wait for two consecutive eligible anomalies; do not assume the scenario guarantees an alert. |
| Database degraded or history missing | Inspect System Settings, the configured SQLite path, free space and backend error log. A fresh clone lacks the ignored local recordings. |

The motor current rating, measured supply voltage, repeatable fixed mounting and temperature calibration remain unverified. Do not perform powered motor experiments or enable live physical inference for this presentation.

## TASK-012 experimental live physical inference

### Experimental physical temperature advisory

In System Settings, enter a warning temperature and a lower clearance temperature, then explicitly enable the advisory for the connected physical session. **32 °C warning and 30 °C clearance are demonstration values only**, not verified motor overheating limits. The advisory starts disabled after every backend restart and does not use temperature calibration to claim a motor fault. Overview, Live Monitoring, and Alerts & History label it **EXPERIMENTAL — UNCALIBRATED TEMPERATURE**. Missing, invalid, and stale readings cannot create a current warning. This rule is independent of Isolation Forest classification and graph impact.

The live `EXPERIMENTAL_PHYSICAL_VIBRATION` path uses the saved `physical-vibration-1` Isolation Forest and nine ordered vibration features. It starts **disabled** on every backend start and requires fresh, compatible 50 Hz vibration windows wholly inside a current `STEADY_RUNNING` interval. The synthetic ten-feature model is used only for `SIMULATED` data. Temperature continues to display independently and is not an input to this vibration-only model.

Before any powered demonstration, identify the motor's rated voltage range and maximum current from a reliable source, measure the actual battery voltage under the intended load with an appropriate meter, and verify that the switch or driver current rating covers the motor maximum current. Fix the motor securely in a repeatable mount, attach the sensors securely to its insulated casing, inspect insulated wiring, and keep the motor supply independent of the ESP32 and laptop USB. The prior handheld recordings do not satisfy fixed mounting. **These checks have not been completed for the current project.** Do not enter guessed values or tick checks that have not been performed.

After completing those checks independently: connect and identify the ESP32 in System Settings; enter the verified numbers, evidence, instrument and checkboxes under **Experimental physical inference**; save the checks for that session; annotate the actual observed motor state in the physical collection panel. The save action keeps mode disabled. Only after the real motor reaches stable operation and `STEADY_RUNNING` is annotated, press **Enable experimental live mode**. The backend also checks the identified firmware and sensor metadata, current session and boot ID, model compatibility, vibration freshness and window quality. A reconnect or backend restart requires the setup checks and enable action again. Disable mode when finished, then stop and disconnect the hardware as usual.

Overview shows the applicable model and availability; AI Diagnostics shows current score, classification and event state. An unavailable result shows its blocker and must never be called NORMAL. Two eligible anomalous predictions confirm an event; three eligible normal predictions resolve it. A confirmed physical event shows **experimental potential dependency impacts** on virtual machines; it does not show measured downstream failures or failure probabilities. `HISTORICAL_OFFLINE` saved assessment stays separate from current `LIVE_HARDWARE` inference. The 166 training windows came from handheld normal operation, below the original 300-window target; the independent 77-window normal-only evaluation cannot establish fault detection accuracy. Physical temperature remains uncalibrated.

## TASK-021 dashboard review

1. Stop and restart through `scripts/stop.ps1` and `scripts/start.ps1`. Open the dashboard URL printed by the launcher (normally `http://127.0.0.1:5173/`; another local port may be selected) and verify that the prior login is rejected; sign in again with the user's own administrator password or viewer OTP. Refresh and move between all seven routes to verify the new session persists. Sign out from the profile menu and verify the dashboard and protected notifications disappear. Do not send an OTP unless you intend to test actual email delivery.
2. At 1920×1080, 1366×768, 1280×720, tablet width and 320px, inspect the header, mobile navigation, Overview metrics, charts, settings tabs, graph and dialogs. Check keyboard focus, no horizontal page scroll, and reduced-motion settings. This visual review remains manual because the available browser preview could not connect to the local server.
3. With acquisition stopped, verify Overview and chart empty states show unavailable information rather than zeros or NORMAL. An administrator may start the normal synthetic simulation; a viewer should see read-only waiting content and disabled acquisition controls.
4. During simulation, inspect actual source-tagged sparklines and chart controls: X/Y/Z legend visibility, available retained time ranges, zoom/pan/reset, fullscreen and display pause. Confirm display pause freezes the chart while backend acquisition counts continue. The temperature gauge shows the configured warning and clearance thresholds; physical temperature remains experimental and uncalibrated.
5. In Signal Analysis, expand processing pipeline stages and compare the observed sampling, FFT and feature values to the API. In AI Diagnostics, inspect the signed score and zero boundary. In Machine Network, run BFS and DFS, then Play, Pause, Previous, Next and Reset; playback should follow the backend traversal order without changing the graph. In Alerts & History, filter and inspect saved notices, then open a report/export. In System Settings, switch categories and confirm unsaved fields remain present. The ADMIN account sees hardware, dataset, inference, user and audit controls; the VIEWER account does not.

## TASK-022 historical analytics review

1. Sign in and open **Alerts & History**. Use the **Alerts**, **Session History**, and **Comparative Analytics** tabs; switching tabs must not start acquisition. Select two to four saved sessions using search, Load more, or a known full session ID. Choose one selected baseline and an operating-state filter, then press **Compare sessions**.
2. For the four previously recorded physical sessions, use `7c6ded41-ef19-48d8-bd4d-b4861d309a74`, `58443b8b-2f82-4a85-9d32-9214242f529d`, `664a2ba5-3739-4611-9e5e-c2a730dfafbd`, and `fd0d03eb-2585-4945-8694-ee40d341aca7`. Compare `ALL`, then `STEADY_RUNNING`. Confirm the saved-state filter reports 64, 54, 48 and 77 valid steady-running feature windows respectively. The recordings are historical and uncalibrated; do not interpret temperature differences as verified overheating or vibration differences as degradation.
3. Inspect per-session provenance, missing-data messages, temperature trends on session-relative time, grouped vibration features, recorded live ML counts, alert counts, and the statistics table. Toggle chart legends, zoom/reset, and fullscreen. Select a different baseline to inspect absolute changes; unverified physical calibration/mounting should suppress deltas. CSV export should include the same selected sessions, state and baseline with unavailable fields blank.
4. Try a duplicate or unknown session ID through the API, and a physical operating-state filter with a simulated session; each must return a validation or not-found response. Confirm a VIEWER can read comparison data but cannot mutate monitoring settings. Browser visual behavior remains a manual check when no authenticated browser session is available to Codex.
# TASK-023 historical replay and personalization demonstration

1. Start the local backend and frontend from the repository root, sign in as an administrator, and leave the motor and USB hardware untouched. Stop any running simulation or serial acquisition.
2. Open **Alerts & History → Historical Replay**. Search the saved session list or paste `7c6ded41-ef19-48d8-bd4d-b4861d309a74`. Select it and inspect original `LIVE_HARDWARE` source, counts, recording date, sampling configuration, calibration and actual operating-state annotations. Selection alone does not play.
3. Press **Play**, then try 0.5×, 1×, 2×, 5× and 10×. Watch elapsed/total time, recorded state, bounded X/Y/Z and temperature charts, READY feature quality and FFT. The FFT rate must reflect recorded timestamps near 50 Hz regardless of speed. Physical temperature is uncalibrated.
4. Press **Pause**, **Resume**, seek to a different time and **Restart**. Immediately after seek/restart, replay analysis should wait for a new complete source-time window. Old anomaly/impact state must clear. Stop replay; the current physical motor state is never implied by the recorded annotation.
5. Open Overview, Live Monitoring, Signal Analysis, AI Diagnostics and Machine Network during active replay. Each shows the replay view and a prominent **REPLAYED · HISTORICAL OFFLINE DATA** badge. Model assessment appears only for source-compatible READY windows, and physical assessment additionally requires confirmed candidate-normal metadata and recorded steady-running state. Graph indices are hypothetical dependency impacts, not failures. No replay event should appear in the live notification bell or create sound/desktop notices.
6. Sign in as a viewer in another browser profile. Confirm the viewer can observe active replay but has no selection/playback controls. API POST replay requests from a viewer must return 403. Refresh or restart the backend: replay should start stopped; original saved session counts and alerts remain unchanged.
7. In the profile menu, choose Light, Dark and System; verify the login page after logout and all seven dashboard pages, charts, graph, dialogs, notifications and narrow layouts. Set a landing page, chart range, graph traversal speed and sidebar state, then refresh. Use **Reset preferences** and confirm defaults. Sign in as another account and confirm settings and notification read state do not carry over.
8. For an administrator account, open **Change password** in the profile menu. Check mismatch validation, current-password requirement and the existing minimum 15-character backend policy. A successful change signs out all sessions; sign in with the new password. Never put a password in screenshots or bug reports.

## TASK-024 local security check

1. With the backend and frontend running locally, sign in as administrator. Refresh the page: the current session should remain valid. Open **System Settings → Security** and inspect the latest audit events, event/result filters and the retention preview. The preview must state that no records were deleted.
2. Use a separate viewer account and confirm monitoring, analytics, replay observation and permitted PDF/CSV downloads work. Confirm that simulation, hardware, threshold and replay controls, user management and the Security panel are unavailable; direct viewer POST requests must return 403. Do not operate hardware during this check.
3. In a disposable test account, make repeated incorrect administrator sign-in attempts. The login page should show the server's retry countdown after HTTP 429. Do not lock out the owner's account for a live demonstration. Sign out normally and check that refresh requires sign-in. The administrator's **Sign out all my sessions** action requires confirmation and signs out the current browser too.
4. Restart only the backend, then refresh: the prior login must be rejected. Keep real SMTP delivery and public deployment outside this demonstration unless separately configured and approved.

## TASK-025 backup and recovery demonstration

1. Sign in locally as an administrator and open **System Settings → Backup & Recovery**. Confirm actual database size, schema, record counts, free space, and the existing verified backup. Refresh statistics only on demand.
2. Create a **Database Backup** and watch progress. View details, verify checksums/integrity, and download the ZIP. Project Data Backup additionally includes the available model artifacts and non-secret configuration. Keep downloaded backups private.
3. Inspect the automatic schedule (Disabled by default) and retention preview. Open a backup's Delete dialog, then cancel. Delete only a disposable backup after confirming its full ID. No old backups are removed automatically.
4. Sign in as a viewer in a separate browser profile and verify that Backup & Recovery is hidden and direct backup APIs/downloads return 403. Unauthenticated requests return 401. Do not restore over the active database; follow [the offline recovery guide](BACKUP_AND_RECOVERY.md) only after stopping services.
