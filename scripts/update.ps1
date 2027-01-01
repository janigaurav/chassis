# Safe update script for Chassis (Windows PowerShell)
# Backs up local config and database, pulls latest commits, rebuilds frontend, and syncs backend.
$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

if (-not (Test-Path (Join-Path $RepoRoot ".git"))) {
  Write-Error "This folder is not a Git checkout. Cannot auto-update."
  exit 1
}

$dirty = git status --porcelain --untracked-files=no
if ($dirty) {
  Write-Error "Tracked files have uncommitted changes. Commit or stash them before updating."
  exit 1
}

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$backupDir = Join-Path $RepoRoot "data\backups\update-$stamp"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null

foreach ($rel in @("data\chassis.db", "data\.local_api_key", "config\local.yaml")) {
  $src = Join-Path $RepoRoot $rel
  if (Test-Path $src) {
    Copy-Item -Path $src -Destination (Join-Path $backupDir (Split-Path $src -Leaf)) -Force
  }
}
Write-Host "Backup saved to $backupDir"

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -eq "HEAD") {
  Write-Error "Detached HEAD detected. Switch to a branch (e.g. main) before updating."
  exit 1
}

Write-Host "Pulling latest commits from origin/$branch..."
git pull --ff-only origin $branch
if ($LASTEXITCODE -ne 0) {
  exit $LASTEXITCODE
}

# Restore any missing user state file from backup
$restoreMap = @{
  "chassis.db" = "data\chassis.db"
  ".local_api_key" = "data\.local_api_key"
  "local.yaml" = "config\local.yaml"
}
foreach ($entry in $restoreMap.GetEnumerator()) {
  $bak = Join-Path $backupDir $entry.Key
  $dst = Join-Path $RepoRoot $entry.Value
  if ((Test-Path $bak) -and (-not (Test-Path $dst))) {
    Copy-Item -Path $bak -Destination $dst -Force
    Write-Host "Restored $($entry.Value) from backup."
  }
}

Write-Host "Syncing backend dependencies..."
Push-Location (Join-Path $RepoRoot "apps\backend")
try {
  uv sync --inexact
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
} finally {
  Pop-Location
}

Write-Host "Rebuilding frontend dashboard..."
Push-Location (Join-Path $RepoRoot "apps\frontend")
try {
  npm.cmd install --no-audit --no-fund
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
  npm.cmd run build
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
} finally {
  Pop-Location
}

Write-Host "Update complete. Start Chassis with: .\scripts\run.ps1"
