param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$stateFile = Join-Path $root '.run\processes.json'
if (-not (Test-Path $stateFile)) { Write-Host 'No tracked launcher processes.'; return }
$state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
foreach ($entry in @($state.frontend, $state.backend)) {
    $process = Get-Process -Id $entry.id -ErrorAction SilentlyContinue
    if ($null -ne $process -and $process.StartTime.ToUniversalTime().ToString('o') -eq ([datetime]$entry.started).ToUniversalTime().ToString('o')) {
        Stop-Process -Id $process.Id
        Write-Host "Stopped tracked process $($process.Id)."
    } else { Write-Host "Tracked process $($entry.id) is no longer running or its PID was reused." }
}
Remove-Item -LiteralPath $stateFile
