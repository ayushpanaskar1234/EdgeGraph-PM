# EdgeGraph-PM

EdgeGraph-PM is a second-year engineering academic prototype for local machine condition monitoring and graph-based dependency impact analysis. One DC motor will be physical; downstream machines will be virtual demonstrations. The planned pipeline is source-labelled ingestion → validation → vibration features → Isolation Forest assessment → directed graph impact → SQLite/FastAPI → React dashboard. Potential graph impact is not a confirmed failure.

## Current status
TASK-004 adds timestamp-aware vibration windows, signal features, FFT spectra, temperature context and three Plotly charts to the synthetic M01 pipeline. The dashboard shows observed sample rates and quality warnings alongside the existing controls and readings. The simulator starts **stopped**; nothing is measured from the physical motor. ML, graph analysis, database persistence, replay and serial hardware remain unimplemented. The API health result means only that the API process responds.

## Verified prerequisites on this Windows workspace
- Python **3.13.7** at `C:\Users\asus\AppData\Local\Programs\Python\Python313\python.exe` (Python 3.15.1 is also present but was not used for the virtual environment).
- pip **26.2.1** with Python 3.13; Node.js **24.22.1**; npm **11.19.1**; Git **2.56.0.windows.2**.
- Vite 8.4.2 requires Node `^20.19.0 || >=22.12.0`; Node 24.22.1 satisfies this. Tailwind CSS 4.3.5 uses `@tailwindcss/vite` and `@import "tailwindcss"`.

## Backend setup and startup (PowerShell)
From the repository root:
```powershell
Set-Location .\backend
& 'C:\Users\asus\AppData\Local\Programs\Python\Python313\python.exe' -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Direct backend dependencies are version-pinned in `backend/requirements.txt`. Environment overrides are listed in `backend/.env.example`; no `.env` file is required for defaults. Open [API docs](http://127.0.0.1:8000/docs) or request [health](http://127.0.0.1:8000/api/health).

## Frontend setup and startup (a second PowerShell window)
From the repository root:
```powershell
Set-Location .\frontend
npm ci
npm run dev
```
Open [dashboard](http://127.0.0.1:5173/). The default API base URL is `http://127.0.0.1:8000`. To change it, copy `frontend/.env.example` to `frontend/.env` and edit `VITE_API_BASE_URL` before starting Vite. Both local frontend origins (`localhost:5173` and `127.0.0.1:5173`) are allowed by backend CORS.

## Use the simulator
With both servers running, open the dashboard and choose Normal, Abnormal Vibration, or Elevated Temperature. Click **Start Simulation**. The dashboard labels all generated values **SIMULATED DATA**. Changing the scenario while running keeps the same session; **Stop Simulation** leaves the last values visible as historical. Starting again creates a new session. The dashboard polls the API about once per second. API restart clears all in-memory readings and counts.

After roughly two seconds of valid vibration samples, the dashboard shows X/Y/Z vibration history, temperature history, a backend-computed FFT spectrum with axis selection, extracted features and sampling quality. Scenario transitions wait until a complete single-scenario window exists. A timing gap or severe jitter suppresses the FFT and shows the reason. The observed rate is calculated from source timestamps; the 100 Hz setting is a target. The temperature trend needs at least five readings over four seconds. These values are synthetic signal descriptions, not machine-health diagnoses.

Defaults are a **target** 100 Hz vibration stream and 1 Hz temperature stream. Normal synthesis uses a roughly 15 Hz periodic signal, small noise, a Z-axis gravity offset and about 30 °C. Abnormal Vibration adds amplitude, a 30 Hz component, noise and occasional impulses. Elevated Temperature ramps toward an illustrative 55 °C. These are scenario inputs, not detected faults or physical operating limits. One observed 200-record vibration history during TASK-003 corresponded to about 79 records/s; exact timing is not guaranteed.

## Available API
| Method and path | Purpose |
|---|---|
| `GET /` and `GET /api/health` | API availability only |
| `GET /api/system/status` | Source, acquisition, counts, freshness and `NOT_EVALUATED` condition |
| `GET /api/simulation/status` | Selected scenario, session and configured target rates |
| `POST /api/simulation/start` | Start; body `{"scenario":"NORMAL"}`; idempotent while running |
| `POST /api/simulation/stop` | Stop; safe to repeat |
| `POST /api/simulation/scenario` | Change scenario without changing the running session |
| `POST /api/data-source/select` | Select `SIMULATED` without starting; other sources return 501 |
| `GET /api/machines/M01/latest` | Latest readings or null, with status and freshness |
| `GET /api/machines/M01/history?type=vibration&limit=100` | Chronological bounded history; `temperature` and a retained `session_id` are also supported |
| `GET /api/processing/status` | Current worker state, window settings and sampling quality |
| `GET /api/machines/M01/features/latest` | Latest typed feature window or explicit unavailable state |
| `GET /api/machines/M01/features/history?limit=100` | Up to 300 retained feature windows; optional `session_id` |
| `GET /api/machines/M01/fft/latest` | Latest valid one-sided amplitude spectrum or null |

Only M01 has readings. Sensor history limit is 1–500; feature history limit is 1–300. Requests and response schemas are visible in [Swagger docs](http://127.0.0.1:8000/docs). `REPLAYED` and `LIVE_HARDWARE` are named future source types, not operational. No fault classification is performed; machine condition remains `NOT_EVALUATED` even in the NORMAL simulation scenario.

Signal processing uses 2 second source-time windows, updates about once per second, and requires 64 samples. Moderate interval jitter triggers linear interpolation for FFT on a grid at the observed effective rate. Duplicate or backward timestamps, gaps above 3 times the median interval, or relative jitter above 0.5 invalidate the spectrum. Actual Windows scheduling can cause intermittent invalid windows; no FFT is shown for them. Mean removal handles DC/gravity offsets only approximately, and an FFT peak cannot identify a fault. Window length determines true frequency resolution (roughly 0.5 Hz here); zero padding would not improve it. Nyquist depends on the observed FFT rate.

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
There is no lint script configured. The tests cover API availability, simulation, ingestion, window quality, feature mathematics, FFT, processing APIs/lifecycle, and frontend controls/states. They do not validate physical hardware or future model behavior.

## Project documents
- [Project specification](docs/PROJECT_SPEC.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Data contract](docs/DATA_CONTRACT.md)
- [Implementation plan](docs/IMPLEMENTATION_PLAN.md)
- [Architectural decisions](docs/DECISIONS.md)
- [Task log](docs/TASK_LOG.md)
- [Test plan](docs/TEST_PLAN.md)
- [Agent guide](AGENTS.md)
