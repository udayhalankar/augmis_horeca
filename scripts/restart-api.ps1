# Restarts the NexaHORECA API (FastAPI on http://127.0.0.1:9001) so changes to .env take effect.
# Usage (PowerShell, in the project folder):  powershell -ExecutionPolicy Bypass -File scripts\restart-api.ps1
$root = Split-Path -Parent $PSScriptRoot
$api  = Join-Path $root 'services\api'
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*uvicorn app.main:app*--port*9001*' } | ForEach-Object {
  try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; Write-Host "Stopped API (process $($_.ProcessId))" } catch {}
}
New-Item -ItemType Directory -Force (Join-Path $root 'artifacts') | Out-Null
$log = Join-Path $root 'artifacts\api-dev.log'
Start-Process -FilePath (Join-Path $api '.venv\Scripts\python.exe') -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','9001' `
  -WorkingDirectory $api -RedirectStandardOutput $log -RedirectStandardError "$log.err" -WindowStyle Hidden
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 1
  try { if ((Invoke-WebRequest 'http://127.0.0.1:9001/api/v1/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { Write-Host 'API restarted: http://127.0.0.1:9001 (log: artifacts\api-dev.log)'; exit 0 } } catch {}
}
Write-Host "API did not answer within 30 seconds. See $log.err"; exit 1
