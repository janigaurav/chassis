$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "apps\backend"

Push-Location $BackendDir
try {
    uv run chassis stop
}
finally {
    Pop-Location
}
