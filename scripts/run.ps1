# Single-command launcher for Chassis (Windows PowerShell)
# Installs or rebuilds local repo dependencies only when missing or outdated, then starts Chassis.
param(
  [switch]$Rebuild,
  [switch]$NoOpen,
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$ChassisArgs
)

$ErrorActionPreference = "Stop"

$filteredArgs = @()
foreach ($arg in $ChassisArgs) {
  if ($arg -ieq "--rebuild") {
    $Rebuild = $true
  } elseif ($arg -ieq "--no-open") {
    $NoOpen = $true
  } else {
    $filteredArgs += $arg
  }
}
$ChassisArgs = $filteredArgs

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "apps\backend"
$FrontendDir = Join-Path $RepoRoot "apps\frontend"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Error "uv is required. Install it from https://docs.astral.sh/uv/getting-started/installation/"
  exit 1
}

function Test-AnyNewer {
  param(
    [string[]]$Paths,
    [datetime]$ReferenceTime
  )
  foreach ($item in $Paths) {
    if (-not (Test-Path $item)) {
      continue
    }
    if ((Get-Item $item).PSIsContainer) {
      $newer = Get-ChildItem -Path $item -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTimeUtc -gt $ReferenceTime } |
        Select-Object -First 1
      if ($newer) {
        return $true
      }
    } elseif ((Get-Item $item).LastWriteTimeUtc -gt $ReferenceTime) {
      return $true
    }
  }
  return $false
}

$venvDir = Join-Path $BackendDir ".venv"
$syncStamp = Join-Path $venvDir ".chassis-sync.stamp"
$pyproject = Join-Path $BackendDir "pyproject.toml"
$needsBackendSync = $Rebuild -or (-not (Test-Path $venvDir)) -or (-not (Test-Path $syncStamp))
if (-not $needsBackendSync -and (Test-Path $pyproject)) {
  if ((Get-Item $pyproject).LastWriteTimeUtc -gt (Get-Item $syncStamp).LastWriteTimeUtc) {
    $needsBackendSync = $true
  }
}

if ($needsBackendSync) {
  Write-Host "Syncing backend dependencies..."
  Push-Location $BackendDir
  try {
    uv sync --inexact
    if ($LASTEXITCODE -ne 0) {
      exit $LASTEXITCODE
    }
  } finally {
    Pop-Location
  }
  New-Item -ItemType File -Path $syncStamp -Force | Out-Null
}

$nodeModules = Join-Path $FrontendDir "node_modules"
$lockFile = Join-Path $FrontendDir "package-lock.json"
$nmStamp = Join-Path $nodeModules ".package-lock.json"
$needsFrontendInstall = $Rebuild -or (-not (Test-Path $nodeModules))
if (-not $needsFrontendInstall -and (Test-Path $lockFile) -and (Test-Path $nmStamp)) {
  if ((Get-Item $lockFile).LastWriteTimeUtc -gt (Get-Item $nmStamp).LastWriteTimeUtc) {
    $needsFrontendInstall = $true
  }
}

$distIndex = Join-Path $FrontendDir "dist\index.html"
$needsFrontendBuild = $Rebuild -or $needsFrontendInstall -or (-not (Test-Path $distIndex))
if (-not $needsFrontendBuild) {
  $distTime = (Get-Item $distIndex).LastWriteTimeUtc
  $watchPaths = @(
    (Join-Path $FrontendDir "src"),
    (Join-Path $FrontendDir "public"),
    (Join-Path $FrontendDir "index.html"),
    (Join-Path $FrontendDir "package.json")
  )
  if (Test-AnyNewer -Paths $watchPaths -ReferenceTime $distTime) {
    $needsFrontendBuild = $true
  }
}

if ($needsFrontendInstall -or $needsFrontendBuild) {
  if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js and npm are required to build the frontend dashboard."
    exit 1
  }
  Push-Location $FrontendDir
  try {
    if ($needsFrontendInstall) {
      Write-Host "Installing frontend dependencies..."
      npm.cmd install --no-audit --no-fund
      if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
      }
    }
    if ($needsFrontendBuild) {
      Write-Host "Building frontend dashboard..."
      npm.cmd run build
      if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
      }
    }
  } finally {
    Pop-Location
  }
}

$rootArgs = @()
$restArgs = @()
$i = 0
while ($i -lt $ChassisArgs.Count) {
  $arg = $ChassisArgs[$i]
  if ($arg -eq "--config" -and ($i + 1) -lt $ChassisArgs.Count) {
    $rootArgs += $arg
    $rootArgs += $ChassisArgs[$i + 1]
    $i += 2
    continue
  }
  if ($arg -like "--config=*") {
    $rootArgs += $arg
    $i += 1
    continue
  }
  $restArgs += $arg
  $i += 1
}

$otherSubcommands = @("stop", "status", "version", "-h", "--help")
$hasOtherSubcommand = $restArgs | Where-Object { $otherSubcommands -contains $_ } | Select-Object -First 1
$hasStart = $restArgs -contains "start"

$finalArgs = @($rootArgs)
if ($hasOtherSubcommand) {
  $finalArgs += $restArgs
} elseif ($hasStart) {
  $finalArgs += $restArgs
  if (-not $NoOpen -and -not ($restArgs -contains "--open")) {
    $finalArgs += "--open"
  }
} else {
  $finalArgs += "start"
  if (-not $NoOpen -and -not ($restArgs -contains "--open")) {
    $finalArgs += "--open"
  }
  $finalArgs += $restArgs
}

uv run --no-sync --directory $BackendDir chassis @finalArgs
exit $LASTEXITCODE
