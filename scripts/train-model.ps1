param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Backend environment missing. Run .\scripts\setup.ps1 first.' }
Push-Location (Join-Path $root 'backend')
try { & $python -m app.machine_learning.trainer; if ($LASTEXITCODE -ne 0) { throw 'Synthetic model training failed.' } }
finally { Pop-Location }
