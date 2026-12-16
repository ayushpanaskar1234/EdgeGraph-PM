param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$vite = Join-Path $root 'frontend\node_modules\vite\bin\vite.js'
$model = Join-Path $root 'backend\data\models\isolation_forest.joblib'
$metadata = Join-Path $root 'backend\data\models\isolation_forest.metadata.json'
$physicalModel = Join-Path $root 'backend\data\models\physical_vibration\isolation_forest_v1.joblib'
$physicalMetadata = Join-Path $root 'backend\data\models\physical_vibration\isolation_forest_v1.metadata.json'
$stateDir = Join-Path $root '.run'
$stateFile = Join-Path $stateDir 'processes.json'
if (-not (Test-Path $python)) { throw "Backend environment missing. Run .\scripts\setup.ps1 first." }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js is unavailable.' }
if (-not (Test-Path $vite)) { throw "Frontend dependencies missing. Run .\scripts\setup.ps1 first." }
if (-not (Test-Path $model) -or -not (Test-Path $metadata)) {
    Write-Warning 'Synthetic model artifact is missing. The API will start with model NOT_TRAINED; run .\scripts\train-model.ps1 when a synthetic demonstration is needed.'
}
if (-not (Test-Path $physicalModel) -or -not (Test-Path $physicalMetadata)) {
    Write-Warning 'Experimental physical model artifact is missing. Historical physical assessment will be unavailable; live physical inference remains disabled.'
}
if (Test-Path $stateFile) {
    try { $previous = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json -ErrorAction Stop }
    catch { throw 'Launcher state is unreadable. Inspect .run\processes.json before changing it.' }
    $trackedActive = $false
    foreach ($entry in @($previous.backend, $previous.frontend)) {
        if ($null -eq $entry -or $null -eq $entry.id -or $null -eq $entry.started) {
            throw 'Launcher state is incomplete. Inspect .run\processes.json before changing it.'
        }
        $tracked = Get-Process -Id $entry.id -ErrorAction SilentlyContinue
        if ($null -ne $tracked) {
            try {
                if ($tracked.StartTime.ToUniversalTime().ToString('o') -eq ([datetime]$entry.started).ToUniversalTime().ToString('o')) { $trackedActive = $true }
            } catch { }
        }
    }
    if ($trackedActive) { throw 'A tracked launcher process is still running. Run .\scripts\stop.ps1 before starting again.' }
    Remove-Item -LiteralPath $stateFile
    Write-Host 'Removed stale launcher state; no processes were stopped.'
}
function Test-LoopbackPortAvailable([int]$port) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
    try { $listener.Start(); return $true }
    catch { return $false }
    finally { $listener.Stop() }
}
if (-not (Test-LoopbackPortAvailable 8000)) { throw 'API port 8000 is unavailable. Stop the service using it before starting EdgeGraph-PM.' }
$frontendPort = @(5173..5180 | Where-Object { Test-LoopbackPortAvailable $_ } | Select-Object -First 1)
if ($frontendPort.Count -eq 0) { throw 'Frontend ports 5173–5180 are unavailable. Free one of these ports and retry.' }
$frontendPort = [int]$frontendPort[0]
# Vite can leave a command lock after an interrupted run. Remove it only when
# its recorded process has ended or its PID now belongs to another process.
$viteLockDir = Join-Path $root 'frontend\node_modules\.vite\lock'
if (Test-Path $viteLockDir) {
    foreach ($lockFile in Get-ChildItem -LiteralPath $viteLockDir -Filter '*.json' -File) {
        try { $lock = Get-Content -LiteralPath $lockFile.FullName -Raw | ConvertFrom-Json -ErrorAction Stop }
        catch { continue }
        if ($lock.command -ne 'dev' -or $lock.root -ne ($root.Replace('\', '/') + '/frontend')) { continue }
        if ($null -eq $lock.pid -or $null -eq $lock.startTime) { continue }
        $lockedProcess = Get-Process -Id $lock.pid -ErrorAction SilentlyContinue
        $stale = $null -eq $lockedProcess
        if (-not $stale) {
            try { $stale = "win32:$($lockedProcess.StartTime.ToUniversalTime().Ticks)" -ne $lock.startTime }
            catch { continue }
        }
        if ($stale) {
            Remove-Item -LiteralPath $lockFile.FullName
            Write-Host "Removed stale Vite lock for PID $($lock.pid)."
        }
    }
}
New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
$backend = $null
$frontend = $null
try {
    $previousOrigins = $env:EDGEGRAPH_ALLOWED_FRONTEND_ORIGINS
    $frontendOrigin = "http://127.0.0.1:$frontendPort"
    $origins = @('http://localhost:5173', 'http://127.0.0.1:5173', $frontendOrigin)
    if ($previousOrigins) { $origins += $previousOrigins.Split(',') }
    $env:EDGEGRAPH_ALLOWED_FRONTEND_ORIGINS = ($origins | Select-Object -Unique) -join ','
    $backend = Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000') -WorkingDirectory (Join-Path $root 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'backend.out.log') -RedirectStandardError (Join-Path $stateDir 'backend.err.log')
    if ($null -eq $previousOrigins) { Remove-Item Env:EDGEGRAPH_ALLOWED_FRONTEND_ORIGINS -ErrorAction SilentlyContinue }
    else { $env:EDGEGRAPH_ALLOWED_FRONTEND_ORIGINS = $previousOrigins }
    $node = (Get-Command node).Source
    $frontend = Start-Process -FilePath $node -ArgumentList @($vite,'--host','127.0.0.1','--port',"$frontendPort",'--strictPort') -WorkingDirectory (Join-Path $root 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'frontend.out.log') -RedirectStandardError (Join-Path $stateDir 'frontend.err.log')
    $ready = $false
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Milliseconds 500
        if ($backend.HasExited -or $frontend.HasExited) { throw 'A service exited during startup. Inspect .run logs.' }
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 1
            $page = Invoke-WebRequest -Uri "$frontendOrigin/" -TimeoutSec 1 -UseBasicParsing
            if ($health.status -eq 'ok' -and $page.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
    }
    if (-not $ready) { throw 'Services did not become ready within 10 seconds. Inspect .run logs.' }
    @{
        backend = @{ id = $backend.Id; started = $backend.StartTime.ToUniversalTime().ToString('o') }
        frontend = @{ id = $frontend.Id; started = $frontend.StartTime.ToUniversalTime().ToString('o') }
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $stateFile
    Write-Host "EdgeGraph-PM is ready: $frontendOrigin/"
    Write-Host 'Stop with .\scripts\stop.ps1'
} catch {
    foreach ($process in @($frontend, $backend)) { if ($null -ne $process -and -not $process.HasExited) { Stop-Process -Id $process.Id -ErrorAction SilentlyContinue } }
    throw
}
