param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$vite = Join-Path $root 'frontend\node_modules\vite\bin\vite.js'
$model = Join-Path $root 'backend\data\models\isolation_forest.joblib'
$metadata = Join-Path $root 'backend\data\models\isolation_forest.metadata.json'
$stateDir = Join-Path $root '.run'
$stateFile = Join-Path $stateDir 'processes.json'
if (-not (Test-Path $python)) { throw "Backend environment missing. Run .\scripts\setup.ps1 first." }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js is unavailable.' }
if (-not (Test-Path $vite)) { throw "Frontend dependencies missing. Run .\scripts\setup.ps1 first." }
if (-not (Test-Path $model) -or -not (Test-Path $metadata)) { throw "Demonstration model missing. Run .\scripts\train-model.ps1 first." }
if (Test-Path $stateFile) { throw "Launcher state exists. Run .\scripts\stop.ps1 and retry." }
foreach ($port in @(8000, 5173)) {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $result = $client.BeginConnect('127.0.0.1', $port, $null, $null)
        if ($result.AsyncWaitHandle.WaitOne(250) -and $client.Connected) { throw "Port $port is already in use." }
    } finally { $client.Dispose() }
}
New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
$backend = $null
$frontend = $null
try {
    $backend = Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000') -WorkingDirectory (Join-Path $root 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'backend.out.log') -RedirectStandardError (Join-Path $stateDir 'backend.err.log')
    $node = (Get-Command node).Source
    $frontend = Start-Process -FilePath $node -ArgumentList @($vite,'--host','127.0.0.1','--port','5173','--strictPort') -WorkingDirectory (Join-Path $root 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'frontend.out.log') -RedirectStandardError (Join-Path $stateDir 'frontend.err.log')
    $ready = $false
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Milliseconds 500
        if ($backend.HasExited -or $frontend.HasExited) { throw 'A service exited during startup. Inspect .run logs.' }
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 1
            $page = Invoke-WebRequest -Uri 'http://127.0.0.1:5173/' -TimeoutSec 1 -UseBasicParsing
            if ($health.status -eq 'ok' -and $page.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
    }
    if (-not $ready) { throw 'Services did not become ready within 10 seconds. Inspect .run logs.' }
    @{
        backend = @{ id = $backend.Id; started = $backend.StartTime.ToUniversalTime().ToString('o') }
        frontend = @{ id = $frontend.Id; started = $frontend.StartTime.ToUniversalTime().ToString('o') }
    } | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $stateFile
    Write-Host 'EdgeGraph-PM is ready: http://127.0.0.1:5173/'
    Write-Host 'Stop with .\scripts\stop.ps1'
} catch {
    foreach ($process in @($frontend, $backend)) { if ($null -ne $process -and -not $process.HasExited) { Stop-Process -Id $process.Id -ErrorAction SilentlyContinue } }
    throw
}
