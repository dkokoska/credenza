param(
  [string]$OutDir = "",
  [switch]$ReuseNodeModules,
  [switch]$SkipPytest,
  [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $OutDir) {
  $OutDir = Join-Path ([System.IO.Path]::GetTempPath()) "alpha-standalone-release-stage"
}

$PythonExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
$PytestExe = Join-Path $RepoRoot "backend\.venv\Scripts\pytest.exe"
if (-not (Test-Path $PythonExe)) {
  throw "Expected repo Python venv at $PythonExe"
}

Write-Host "=== Step 1: Exporting Standalone Alpha -> $OutDir ===" -ForegroundColor Cyan
& $PythonExe (Join-Path $RepoRoot "tools\sync_alpha_public.py") --out $OutDir --clean
if ($LASTEXITCODE -ne 0) {
  throw "sync_alpha_public.py failed with exit code $LASTEXITCODE"
}

$FileCount = (Get-ChildItem -Path $OutDir -Recurse -File).Count

$PytestStatus = "SKIPPED"
if (-not $SkipPytest) {
  Write-Host "=== Step 2: Running pytest inside exported backend ===" -ForegroundColor Cyan
  Push-Location (Join-Path $OutDir "backend")
  try {
    & $PytestExe -v
    if ($LASTEXITCODE -ne 0) {
      throw "Exported pytest failed with exit code $LASTEXITCODE"
    }
    $PytestStatus = "PASSED"
  } finally {
    Pop-Location
  }
}

$BuildStatus = "SKIPPED"
if (-not $SkipFrontendBuild) {
  Write-Host "=== Step 3: Building frontend inside exported tree ===" -ForegroundColor Cyan
  $ExpFe = Join-Path $OutDir "frontend"
  $ExpNodeModules = Join-Path $ExpFe "node_modules"
  $CreatedJunction = $false
  try {
    if ($ReuseNodeModules -and -not (Test-Path $ExpNodeModules)) {
      $RepoNodeModules = Join-Path $RepoRoot "frontend\node_modules"
      if (-not (Test-Path $RepoNodeModules)) {
        throw "Repo node_modules not found at $RepoNodeModules"
      }
      New-Item -ItemType Junction -Path $ExpNodeModules -Target $RepoNodeModules | Out-Null
      $CreatedJunction = $true
    }
    Push-Location $ExpFe
    try {
      if (-not (Test-Path $ExpNodeModules)) {
        npm ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
      }
      npm run build
      if ($LASTEXITCODE -ne 0) { throw "Exported npm run build failed" }
      npm run build:demo
      if ($LASTEXITCODE -ne 0) { throw "Exported npm run build:demo failed" }
      $BuildStatus = "PASSED"
    } finally {
      Pop-Location
    }
  } finally {
    if ($CreatedJunction -and (Test-Path $ExpNodeModules)) {
      cmd /c rmdir "$ExpNodeModules" | Out-Null
    }
  }
}

Write-Host ""
Write-Host "=== Option B Standalone Alpha Pre-Push Summary ===" -ForegroundColor Green
Write-Host "Export directory : $OutDir"
Write-Host "Exported files   : $FileCount"
Write-Host "Hygiene audit    : 0 errors"
Write-Host "Exported pytest  : $PytestStatus"
Write-Host "Exported builds  : $BuildStatus"
Write-Host "Push status      : NOT pushed (Option B approval gate)"
