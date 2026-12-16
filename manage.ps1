param(
    [ValidateSet("start", "stop", "restart", "rebuild", "status", "logs", "dev", "firewall")]
    [string]$Action = "status",
    [int]$Port = 8080,
    [int]$CallerPid = 0,
    [switch]$Follow,
    [switch]$Reload,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
$DistIndex = Join-Path $FrontendDir "dist\index.html"
$RunDir = Join-Path $RootDir ".run"
$PidFile = Join-Path $RunDir "server.pid"
$OutLog = Join-Path $RunDir "server.log"
$ErrLog = Join-Path $RunDir "server.err.log"

if (!(Test-Path $RunDir)) {
    New-Item -ItemType Directory -Path $RunDir -Force | Out-Null
}

function Get-LanIp {
    try {
        $addrs = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object {
                $_.IPAddress -ne "127.0.0.1" -and
                $_.IPAddress -notlike "169.254.*" -and
                $_.PrefixOrigin -ne "WellKnown"
            } |
            Sort-Object @{ Expression = { if ($_.InterfaceAlias -match "Wi-Fi|Ethernet") { 0 } else { 1 } } }, InterfaceMetric
        if ($addrs -and $addrs.Count -gt 0) {
            return $addrs[0].IPAddress
        }
        if ($addrs) {
            return $addrs.IPAddress
        }
    } catch {
        # ignore and fall back
    }
    return "localhost"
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
    } catch {
        # fall through to netstat below
    }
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

function Get-ProtectedSelfTreePids {
    param([hashtable]$ChildrenByParent)
    $protected = New-Object 'System.Collections.Generic.HashSet[int]'
    $queue = New-Object System.Collections.Generic.Queue[int]
    $selfPid = [int]$PID
    [void]$protected.Add($selfPid)
    $queue.Enqueue($selfPid)
    try {
        if ($null -eq $ChildrenByParent) {
            $ChildrenByParent = @{}
            $all = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue
            if ($null -ne $all) {
                foreach ($item in $all) {
                    $ppid = [int]$item.ParentProcessId
                    if (!$ChildrenByParent.ContainsKey($ppid)) {
                        $ChildrenByParent[$ppid] = New-Object System.Collections.Generic.List[int]
                    }
                    [void]$ChildrenByParent[$ppid].Add([int]$item.ProcessId)
                }
            }
        }
        while ($queue.Count -gt 0) {
            $curr = $queue.Dequeue()
            if ($ChildrenByParent.ContainsKey($curr)) {
                foreach ($ch in $ChildrenByParent[$curr]) {
                    if ($protected.Add([int]$ch)) {
                        $queue.Enqueue([int]$ch)
                    }
                }
            }
        }
    } catch {
        # keep at least current PID protected
    }
    return ,$protected
}

function Kill-ProcessTree {
    param([int]$TargetPid)
    if ($TargetPid -le 0) { return }
    $protected = New-Object 'System.Collections.Generic.HashSet[int]'
    [void]$protected.Add([int]$PID)
    try {
        $all = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue
        if ($null -ne $all) {
            $childrenByParent = @{}
            foreach ($item in $all) {
                $ppid = [int]$item.ParentProcessId
                if (!$childrenByParent.ContainsKey($ppid)) {
                    $childrenByParent[$ppid] = New-Object System.Collections.Generic.List[int]
                }
                [void]$childrenByParent[$ppid].Add([int]$item.ProcessId)
            }
            $protected = Get-ProtectedSelfTreePids -ChildrenByParent $childrenByParent
            $toKill = New-Object System.Collections.Generic.List[int]
            $queue = New-Object System.Collections.Generic.Queue[int]
            $queue.Enqueue($TargetPid)
            while ($queue.Count -gt 0) {
                $curr = $queue.Dequeue()
                if ($protected.Contains($curr)) { continue }
                if (!$toKill.Contains($curr)) { $toKill.Add($curr) }
                if ($childrenByParent.ContainsKey($curr)) {
                    foreach ($ch in $childrenByParent[$curr]) {
                        if (!$protected.Contains($ch) -and !$toKill.Contains($ch)) {
                            $queue.Enqueue($ch)
                        }
                    }
                }
            }
            # Stop children before parent
            for ($i = $toKill.Count - 1; $i -ge 0; $i--) {
                $killId = [int]$toKill[$i]
                try {
                    Stop-Process -Id $killId -Force -ErrorAction SilentlyContinue
                } catch {}
            }
            return
        }
    } catch {
        # fallback below
    }
    if (!$protected.Contains($TargetPid)) {
        try {
            $p = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
            if ($null -ne $p) {
                Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue
            }
        } catch {}
    }
}

function Stop-ServerTree {
    param(
        [int]$TargetPort,
        [int]$TargetCallerPid = 0
    )
    $killedAny = $false

    $existingListeners = @(Get-PortListeners -TargetPort $TargetPort)
    if (!$Force -and ($existingListeners.Count -gt 0 -or $TargetCallerPid -gt 0)) {
        $drainDeadline = (Get-Date).AddSeconds(8)
        $announcedDrain = $false
        while ((Get-Date) -lt $drainDeadline) {
            try {
                $jobsResp = Invoke-RestMethod -Uri "http://127.0.0.1:$TargetPort/api/system/jobs" -TimeoutSec 2 -ErrorAction Stop
                $active = @($jobsResp.jobs | Where-Object { $_.running -eq $true })
                if ($active.Count -eq 0) { break }
                if (!$announcedDrain) {
                    $names = ($active | ForEach-Object { $_.name }) -join ", "
                    Write-Host "Waiting up to 8s for active background job(s) to finish: $names (pass -Force to skip)..." -ForegroundColor Yellow
                    $announcedDrain = $true
                }
                Start-Sleep -Milliseconds 1000
            } catch {
                break
            }
        }
    }

    if (Test-Path $PidFile) {
        $rawPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($rawPid -match "^\d+$") {
            $savedPid = [int]$rawPid
            $proc = Get-Process -Id $savedPid -ErrorAction SilentlyContinue
            if ($null -ne $proc) {
                Write-Host "Stopping tracked server process tree (PID $savedPid)..." -ForegroundColor Yellow
                Kill-ProcessTree -TargetPid $savedPid
                $killedAny = $true
            }
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }

    if ($TargetCallerPid -gt 0) {
        $callerProc = Get-Process -Id $TargetCallerPid -ErrorAction SilentlyContinue
        if ($null -ne $callerProc) {
            Write-Host "Stopping caller server process tree (PID $TargetCallerPid)..." -ForegroundColor Yellow
            Kill-ProcessTree -TargetPid $TargetCallerPid
            $killedAny = $true
        }
    }

    $listeners = @(Get-PortListeners -TargetPort $TargetPort)
    foreach ($lp in $listeners) {
        Write-Host "Stopping listener on port $TargetPort (PID $lp)..." -ForegroundColor Yellow
        Kill-ProcessTree -TargetPid ([int]$lp)
        $killedAny = $true
    }

    $deadline = (Get-Date).AddSeconds(8)
    $retryKillDone = $false
    while ((Get-Date) -lt $deadline) {
        $remaining = @(Get-PortListeners -TargetPort $TargetPort)
        if ($remaining.Count -eq 0) { break }
        if (!$retryKillDone -and ($deadline - (Get-Date)).TotalSeconds -lt 5) {
            $retryKillDone = $true
            foreach ($rp in $remaining) {
                Kill-ProcessTree -TargetPid ([int]$rp)
            }
        }
        Start-Sleep -Milliseconds 250
    }

    $stillBusy = @(Get-PortListeners -TargetPort $TargetPort)
    if ($stillBusy.Count -gt 0) {
        Write-Warning "Port $TargetPort is still held by PID(s): $($stillBusy -join ', '). Try running PowerShell as Administrator."
        return $false
    }

    if ($killedAny) {
        Write-Host "Server stopped cleanly." -ForegroundColor Green
    } else {
        Write-Host "No running server found on port $TargetPort." -ForegroundColor DarkGray
    }
    return $true
}

function Build-Frontend {
    Write-Host "Building frontend production bundle (frontend/dist)..." -ForegroundColor Cyan
    Push-Location $FrontendDir
    try {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) {
            throw "Frontend build failed with exit code $LASTEXITCODE."
        }
    } finally {
        Pop-Location
    }
    Write-Host "Frontend build complete." -ForegroundColor Green
}

function Start-SingleServer {
    param([int]$TargetPort)

    if (!(Test-Path $PythonExe)) {
        throw "Backend virtualenv python not found at $PythonExe"
    }

    if (!(Test-Path $DistIndex)) {
        Write-Host "frontend/dist missing — building once before start..." -ForegroundColor Yellow
        Build-Frontend
    }

    $existing = @(Get-PortListeners -TargetPort $TargetPort)
    if ($existing.Count -gt 0 -or (Test-Path $PidFile)) {
        $ok = Stop-ServerTree -TargetPort $TargetPort
        if (!$ok) {
            throw "Cannot start on port $TargetPort because it is still occupied."
        }
    }

    if (Test-Path $OutLog) { Remove-Item $OutLog -Force -ErrorAction SilentlyContinue }
    if (Test-Path $ErrLog) { Remove-Item $ErrLog -Force -ErrorAction SilentlyContinue }

    $uvicornArgs = @("-u", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "$TargetPort")
    if ($Reload) {
        $uvicornArgs += @("--reload", "--reload-dir", "app")
    }

    Write-Host "Starting StockPicker Unified LAN server on 0.0.0.0:$TargetPort..." -ForegroundColor Cyan
    $proc = Start-Process -FilePath $PythonExe `
        -ArgumentList $uvicornArgs `
        -WorkingDirectory $BackendDir `
        -RedirectStandardOutput $OutLog `
        -RedirectStandardError $ErrLog `
        -WindowStyle Hidden `
        -PassThru

    Set-Content -Path $PidFile -Value $proc.Id -Encoding Ascii

    $healthy = $false
    $deadline = (Get-Date).AddSeconds(35)
    while ((Get-Date) -lt $deadline) {
        if ($proc.HasExited) {
            Write-Host "Server process exited unexpectedly (code $($proc.ExitCode))." -ForegroundColor Red
            if (Test-Path $ErrLog) {
                Get-Content $ErrLog -Tail 30 | Write-Host -ForegroundColor Red
            }
            Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
            throw "Server crashed on startup."
        }
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$TargetPort/api/health" -TimeoutSec 2 -ErrorAction Stop
            if ($resp.status -eq "ok") {
                $healthy = $true
                break
            }
        } catch {
            Start-Sleep -Milliseconds 400
        }
    }

    if (!$healthy) {
        Write-Warning "Server PID $($proc.Id) started, but /api/health did not respond within 25s. Check .\manage.ps1 logs"
    } else {
        Write-Host "Server is UP and healthy!" -ForegroundColor Green
    }

    $lanIp = Get-LanIp
    Write-Host ""
    Write-Host "  PID       : $($proc.Id)" -ForegroundColor White
    Write-Host "  Mode      : $(if ($Reload) { 'Auto-Reload (watches backend/app)' } else { 'Standard (single worker)' })" -ForegroundColor DarkCyan
    Write-Host "  Local URL : http://127.0.0.1:$TargetPort" -ForegroundColor Cyan
    Write-Host "  LAN URL   : http://${lanIp}:$TargetPort" -ForegroundColor Green
    Write-Host "  Logs      : $RunDir" -ForegroundColor DarkGray
    Write-Host "  Tip       : Rebuilding frontend/dist serves immediately without restarting Python." -ForegroundColor DarkGray
    Write-Host ""
}

function Show-Status {
    param([int]$TargetPort)
    $lanIp = Get-LanIp
    $trackedPid = $null
    $trackedAlive = $false

    if (Test-Path $PidFile) {
        $raw = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($raw -match "^\d+$") {
            $trackedPid = [int]$raw
            $trackedAlive = $null -ne (Get-Process -Id $trackedPid -ErrorAction SilentlyContinue)
        }
    }

    $listeners = @(Get-PortListeners -TargetPort $TargetPort)
    $healthOk = $false
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$TargetPort/api/health" -TimeoutSec 2 -ErrorAction Stop
        if ($resp.status -eq "ok") { $healthOk = $true }
    } catch {
        $healthOk = $false
    }

    Write-Host "StockPicker Server Status (Port $TargetPort)" -ForegroundColor Cyan
    Write-Host "  Tracked PID : $(if ($trackedPid) { "$trackedPid (alive=$trackedAlive)" } else { 'none' })"
    Write-Host "  Port $TargetPort  : $(if ($listeners.Count -gt 0) { "LISTENING (PID $($listeners -join ', '))" } else { 'not listening' })"
    Write-Host "  Health API  : $(if ($healthOk) { 'OK' } else { 'unreachable' })"
    Write-Host "  LAN URL     : http://${lanIp}:$TargetPort"
}

function Show-Logs {
    if ($Follow) {
        $files = @()
        if (Test-Path $OutLog) { $files += $OutLog }
        if (Test-Path $ErrLog) { $files += $ErrLog }
        if ($files.Count -eq 0) {
            Write-Host "No log files yet in $RunDir." -ForegroundColor DarkGray
            return
        }
        Write-Host "Streaming logs (Ctrl+C to exit)..." -ForegroundColor Cyan
        Get-Content -Path $ErrLog -Tail 40 -Wait
        return
    }

    if (Test-Path $OutLog) {
        Write-Host "=== stdout ($OutLog) ===" -ForegroundColor Cyan
        Get-Content $OutLog -Tail 40
    }
    if (Test-Path $ErrLog) {
        Write-Host "=== stderr ($ErrLog) ===" -ForegroundColor Yellow
        Get-Content $ErrLog -Tail 40
    }
    if (!(Test-Path $OutLog) -and !(Test-Path $ErrLog)) {
        Write-Host "No log files found in $RunDir." -ForegroundColor DarkGray
    }
}

function Start-DevMode {
    param([int]$TargetPort)
    Stop-ServerTree -TargetPort $TargetPort | Out-Null
    $lanIp = Get-LanIp

    Write-Host "Starting foreground DEV mode (Backend 0.0.0.0:$TargetPort --reload + Vite 0.0.0.0:5173)..." -ForegroundColor Cyan
    $backend = Start-Process -FilePath $PythonExe `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "$TargetPort", "--reload" `
        -WorkingDirectory $BackendDir `
        -PassThru

    $frontend = Start-Process -FilePath "npm.cmd" `
        -ArgumentList "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173" `
        -WorkingDirectory $FrontendDir `
        -PassThru

    Write-Host "  Dev UI (Local) : http://127.0.0.1:5173" -ForegroundColor Cyan
    Write-Host "  Dev UI (LAN)   : http://${lanIp}:5173" -ForegroundColor Green
    Write-Host "Press Ctrl+C to stop both servers cleanly." -ForegroundColor Yellow

    try {
        Wait-Process -Id $backend.Id, $frontend.Id
    } finally {
        Kill-ProcessTree -TargetPid $backend.Id
        Kill-ProcessTree -TargetPid $frontend.Id
    }
}

function Configure-Firewall {
    param([int]$TargetPort)
    $ruleName = "StockPicker-LAN-$TargetPort"
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    $isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

    if (!$isAdmin) {
        Write-Warning "Administrator rights are required to modify Windows Defender Firewall."
        Write-Host "Run this command in an elevated PowerShell window:" -ForegroundColor Yellow
        Write-Host "  netsh advfirewall firewall add rule name=`"$ruleName`" dir=in action=allow protocol=TCP localport=$TargetPort profile=private" -ForegroundColor Cyan
        return
    }

    & netsh advfirewall firewall delete rule name="$ruleName" 2>$null | Out-Null
    & netsh advfirewall firewall add rule name="$ruleName" dir=in action=allow protocol=TCP localport=$TargetPort profile=private
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Firewall rule '$ruleName' (TCP port $TargetPort, Private network) enabled." -ForegroundColor Green
    } else {
        Write-Warning "Firewall rule creation returned exit code $LASTEXITCODE."
    }
}

switch ($Action) {
    "start"    { Start-SingleServer -TargetPort $Port }
    "stop"     { Stop-ServerTree -TargetPort $Port -TargetCallerPid $CallerPid | Out-Null }
    "restart"  {
        $ok = Stop-ServerTree -TargetPort $Port -TargetCallerPid $CallerPid
        if ($ok) { Start-SingleServer -TargetPort $Port }
    }
    "rebuild"  {
        Build-Frontend
        $ok = Stop-ServerTree -TargetPort $Port -TargetCallerPid $CallerPid
        if ($ok) { Start-SingleServer -TargetPort $Port }
    }
    "status"   { Show-Status -TargetPort $Port }
    "logs"     { Show-Logs }
    "dev"      { Start-DevMode -TargetPort $Port }
    "firewall" { Configure-Firewall -TargetPort $Port }
}
