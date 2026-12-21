param(
    [ValidateSet("start", "stop", "restart", "rebuild", "status", "logs", "dev")]
    [string]$Action = "status",
    [int]$Port = 8085,
    [int]$CallerPid = 0,
    [switch]$Follow,
    [switch]$Reload
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
$DistIndex = Join-Path $FrontendDir "dist-alpha\index.html"
$RunDir = Join-Path $RootDir ".run"
$PidFile = Join-Path $RunDir "alpha-server.pid"
$OutLog = Join-Path $RunDir "alpha-server.log"
$ErrLog = Join-Path $RunDir "alpha-server.err.log"

if (!(Test-Path $RunDir)) {
    New-Item -ItemType Directory -Path $RunDir -Force | Out-Null
}

function Get-PortListeners {
    param([int]$TargetPort)
    $pids = New-Object System.Collections.Generic.List[int]
    try {
        $conns = Get-NetTCPConnection -LocalPort $TargetPort -State Listen -ErrorAction SilentlyContinue
        foreach ($c in $conns) {
            $owner = [int]$c.OwningProcess
            if ($owner -gt 0 -and !$pids.Contains($owner)) {
                $pids.Add($owner)
            }
        }
    } catch { }
    if ($pids.Count -eq 0) {
        $lines = netstat -ano | Select-String (":$TargetPort\s+.*LISTENING\s+(\d+)$")
        foreach ($m in $lines) {
            $owner = [int]$m.Matches[0].Groups[1].Value
            if ($owner -gt 0 -and !$pids.Contains($owner)) {
                $pids.Add($owner)
            }
        }
    }
    return $pids.ToArray()
}

function Kill-ProcessTree {
    param([int]$TargetPid)
    if ($TargetPid -le 0 -or $TargetPid -eq $PID -or ($CallerPid -gt 0 -and $TargetPid -eq $CallerPid)) {
        return
    }
    try {
        & taskkill /PID $TargetPid /T /F 2>$null | Out-Null
    } catch {
        Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue
    }
}

function Stop-AlphaServer {
    param([int]$TargetPort)
    $listeners = @(Get-PortListeners -TargetPort $TargetPort)
    if ($listeners.Count -eq 0 -and (Test-Path $PidFile)) {
        $saved = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($saved -match "^\d+$") {
            $listeners = @([int]$saved)
        }
    }
    if ($listeners.Count -eq 0) {
        Write-Host "No running Alpha server found on port $TargetPort." -ForegroundColor DarkGray
        if (Test-Path $PidFile) { Remove-Item $PidFile -Force -ErrorAction SilentlyContinue }
        return $true
    }
    foreach ($lp in @($listeners)) {
        Write-Host "Stopping Alpha server on port $TargetPort (PID $lp)..." -ForegroundColor Yellow
        Kill-ProcessTree -TargetPid ([int]$lp)
    }
    Start-Sleep -Milliseconds 600
    if (Test-Path $PidFile) { Remove-Item $PidFile -Force -ErrorAction SilentlyContinue }
    $remaining = @(Get-PortListeners -TargetPort $TargetPort)
    if ($remaining.Count -gt 0) {
        Write-Warning "Port $TargetPort is still held by PID(s): $($remaining -join ', ')."
        return $false
    }
    Write-Host "Alpha server stopped." -ForegroundColor Green
    return $true
}

function Build-AlphaFrontend {
    Write-Host "Building Alpha standalone frontend (dist-alpha)..." -ForegroundColor Cyan
    Push-Location $FrontendDir
    try {
        & npm run build:alpha
        if ($LASTEXITCODE -ne 0) {
            throw "npm run build:alpha failed with exit code $LASTEXITCODE"
        }
    } finally {
        Pop-Location
    }
}

function Start-AlphaServer {
    param([int]$TargetPort)
    if (!(Test-Path $PythonExe)) {
        throw "Backend virtualenv Python not found at $PythonExe"
    }
    if (!(Test-Path $DistIndex)) {
        Build-AlphaFrontend
    }
    $existing = @(Get-PortListeners -TargetPort $TargetPort)
    if ($existing.Count -gt 0) {
        $ok = Stop-AlphaServer -TargetPort $TargetPort
        if (!$ok) { throw "Cannot start Alpha on port $TargetPort because it is still occupied." }
    }
    $env:ALPHA_STANDALONE = "1"
    $uvicornArgs = @("-u", "-m", "uvicorn", "app.alpha_main:app", "--host", "0.0.0.0", "--port", "$TargetPort")
    if ($Reload) { $uvicornArgs += "--reload" }
    Write-Host "Starting Standalone Alpha server on http://127.0.0.1:$TargetPort ..." -ForegroundColor Cyan
    $proc = Start-Process -FilePath $PythonExe -ArgumentList $uvicornArgs -WorkingDirectory $BackendDir `
        -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog -WindowStyle Hidden -PassThru
    Set-Content -Path $PidFile -Value $proc.Id -Encoding ascii

    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 300
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$TargetPort/api/health" -TimeoutSec 2 -ErrorAction Stop
            if ($resp.status -eq "ok") {
                $ready = $true
                break
            }
        } catch { }
    }
    if ($ready) {
        Write-Host "Alpha Standalone is LIVE (PID $($proc.Id)) -> http://127.0.0.1:$TargetPort" -ForegroundColor Green
    } else {
        Write-Warning "Alpha started (PID $($proc.Id)) but /api/health did not respond yet. Check $ErrLog"
    }
}

switch ($Action) {
    "start"   { Start-AlphaServer -TargetPort $Port }
    "stop"    { [void](Stop-AlphaServer -TargetPort $Port) }
    "restart" { [void](Stop-AlphaServer -TargetPort $Port); Start-AlphaServer -TargetPort $Port }
    "rebuild" { Build-AlphaFrontend; [void](Stop-AlphaServer -TargetPort $Port); Start-AlphaServer -TargetPort $Port }
    "dev"     {
        $env:ALPHA_STANDALONE = "1"
        Push-Location $FrontendDir
        try { & npm run dev:alpha } finally { Pop-Location }
    }
    "logs"    {
        if (Test-Path $ErrLog) {
            if ($Follow) { Get-Content $ErrLog -Tail 60 -Wait }
            else { Get-Content $ErrLog -Tail 60 }
        } else {
            Write-Host "No Alpha log file at $ErrLog yet." -ForegroundColor DarkGray
        }
    }
    "status"  {
        $listeners = @(Get-PortListeners -TargetPort $Port)
        if ($listeners.Count -gt 0) {
            Write-Host "Alpha Standalone RUNNING on port $Port (PID: $($listeners -join ', '))" -ForegroundColor Green
            try {
                $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
                Write-Host "  app=$($h.app_name) scope=$($h.standalone_app) uptime=$($h.uptime_sec)s" -ForegroundColor Cyan
            } catch { }
        } else {
            Write-Host "Alpha Standalone STOPPED (port $Port)" -ForegroundColor DarkGray
        }
    }
}
