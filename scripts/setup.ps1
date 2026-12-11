param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
if (-not (Test-Path (Join-Path $backend 'requirements.txt'))) { throw 'Backend requirements missing.' }
if (-not (Test-Path (Join-Path $frontend 'package-lock.json'))) { throw 'Frontend lockfile missing.' }
if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'Python is unavailable. Install Python 3.13 manually.' }
if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Node.js/npm are unavailable. Install them manually.' }
$python = Join-Path $backend '.venv\Scripts\python.exe'
$newEnvironment = -not (Test-Path $python)
if ($newEnvironment) { Push-Location $backend; try { python -m venv .venv } finally { Pop-Location } }
if (-not (Test-Path $python)) { throw 'Could not create the backend virtual environment.' }
if ($newEnvironment) {
    Push-Location $backend
    try { & $python -m pip install -r requirements.txt; if ($LASTEXITCODE -ne 0) { throw 'Backend dependency install failed.' } }
    finally { Pop-Location }
}
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Existing backend environment has dependency conflicts. Inspect before changing it.' }
& $python -c 'import fastapi, uvicorn, numpy, scipy, sklearn, networkx, sqlalchemy, serial, pytest'
if ($LASTEXITCODE -ne 0) { throw 'Backend packages are missing. Run backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt from the project root.' }
if (-not (Test-Path (Join-Path $frontend 'node_modules\vite\bin\vite.js'))) {
    Push-Location $frontend
    try { npm.cmd ci --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency install failed.' } }
    finally { Pop-Location }
}
Write-Host 'Project environments are available.'
