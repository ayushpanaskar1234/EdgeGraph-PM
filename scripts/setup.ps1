param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
if (-not (Test-Path (Join-Path $backend 'requirements.txt'))) { throw 'Backend requirements missing.' }
if (-not (Test-Path (Join-Path $frontend 'package-lock.json'))) { throw 'Frontend lockfile missing.' }
if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Node.js/npm are unavailable. Install them manually.' }
$python = Join-Path $backend '.venv\Scripts\python.exe'
$newEnvironment = -not (Test-Path $python)
if ($newEnvironment) {
    $python313 = $null
    $pythonOnPath = Get-Command python -ErrorAction SilentlyContinue
    $candidates = @($env:EDGEGRAPH_PYTHON313, (Join-Path $env:USERPROFILE 'AppData\Local\Programs\Python\Python313\python.exe'),
                    $pythonOnPath.Source, 'C:\Program Files\Python313\python.exe')
    foreach ($candidate in $candidates) {
        if (-not $candidate -or -not (Test-Path $candidate)) { continue }
        $version = & $candidate -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>$null
        if ($LASTEXITCODE -eq 0 -and $version -eq '3.13') { $python313 = $candidate; break }
    }
    if (-not $python313) { throw 'Python 3.13 is unavailable. Install it or set EDGEGRAPH_PYTHON313 before creating the backend environment.' }
    Push-Location $backend
    try { & $python313 -m venv .venv; if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 environment creation failed.' } }
    finally { Pop-Location }
}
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
