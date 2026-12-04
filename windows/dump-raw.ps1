# MELCloud connection test (README step 5): prints the raw data and the normalized state.
# Needs MELCLOUD_BACKEND=pymelcloudhome, MELCLOUD_EMAIL and MELCLOUD_PASSWORD in backend\lampo.env
# and an installed Chrome: MELCLOUD_CHROMIUM_PATH (see README: Windows tips)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'load-env.ps1')
# The test always talks to the real MELCloud, even if the server still runs in fake mode
$env:MELCLOUD_BACKEND = 'pymelcloudhome'
$backend = Resolve-Path (Join-Path $PSScriptRoot '..\backend')
Push-Location $backend
try { & (Join-Path $backend '.venv\Scripts\python.exe') -m app.tools.dump_raw } finally { Pop-Location }
