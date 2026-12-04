# Loads backend/lampo.env into the current process environment (Windows counterpart of systemd's EnvironmentFile).
# Values are not expanded, so $ characters (e.g. in the password hash) are kept as they are.
param([string]$EnvFile = (Join-Path $PSScriptRoot '..\backend\lampo.env'))

if (-not (Test-Path $EnvFile)) { throw "Settings file not found: $EnvFile" }
foreach ($line in Get-Content -Encoding UTF8 $EnvFile) {
    $t = $line.Trim()
    if (-not $t -or $t.StartsWith('#')) { continue }
    $i = $t.IndexOf('=')
    if ($i -lt 1) { continue }
    $name = $t.Substring(0, $i).Trim()
    $value = $t.Substring($i + 1).Trim()
    if ($value.Length -ge 2 -and (($value[0] -eq "'" -and $value[-1] -eq "'") -or ($value[0] -eq '"' -and $value[-1] -eq '"'))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    [Environment]::SetEnvironmentVariable($name, $value, 'Process')
}
