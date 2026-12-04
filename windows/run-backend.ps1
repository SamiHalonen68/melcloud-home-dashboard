# Starts the backend: http://127.0.0.1:8000  (also serves the built frontend)
#   powershell -ExecutionPolicy Bypass -File windows\run-backend.ps1
#   ... -Reload   reloads code changes automatically (ONLY with MELCLOUD_BACKEND=fake:
#                 in reload mode the Windows event loop cannot start the headless browser)
param([switch]$Reload, [int]$Port = 8000)
$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'load-env.ps1')
$backend = Resolve-Path (Join-Path $PSScriptRoot '..\backend')
$python = Join-Path $backend '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "venv missing: cd backend; python -m venv .venv; .venv\Scripts\pip install -r requirements.txt" }

$uvArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', $Port, '--ws', 'none')
if ($Reload) {
    if ($env:MELCLOUD_BACKEND -ne 'fake') { Write-Warning '-Reload is only useful in fake mode (the MELCloud login browser does not work in reload mode on Windows).' }
    $uvArgs += @('--reload', '--reload-dir', 'app')
}
Push-Location $backend
try { & $python @uvArgs } finally { Pop-Location }
