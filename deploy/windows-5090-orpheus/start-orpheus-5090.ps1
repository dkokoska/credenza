<#
.SYNOPSIS
    Sets up and launches Orpheus-FastAPI on a Windows RTX 5090 PC (port 5005)
    for Credenza / Metis remote TTS with automatic Ubuntu Kokoro fallback.
.DESCRIPTION
    Expects LM Studio (or llama-server) to be serving orpheus-3b-0.1-ft-Q8_0.gguf
    on http://127.0.0.1:1234/v1/completions.
#>
param(
    [string]$InstallDir = "$env:USERPROFILE\orpheus-5090",
    [string]$LlmApiUrl = "http://127.0.0.1:1234/v1/completions",
    [int]$Port = 5005
)

$ErrorActionPreference = "Stop"

Write-Host "==> Metis Orpheus 5090 Worker" -ForegroundColor Cyan
Write-Host "    InstallDir : $InstallDir"
Write-Host "    LLM API    : $LlmApiUrl"
Write-Host "    Listen     : 0.0.0.0:$Port"

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "git is required. Install Git for Windows and re-run."
}
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.10+ is required. Install Python and re-run."
}

# Clone or update Orpheus-FastAPI
if (-not (Test-Path "$InstallDir\.git")) {
    Write-Host "==> Cloning lex-au/Orpheus-FastAPI..." -ForegroundColor Yellow
    git clone https://github.com/lex-au/Orpheus-FastAPI.git $InstallDir
} else {
    Write-Host "==> Updating existing Orpheus-FastAPI checkout..." -ForegroundColor Yellow
    git -C $InstallDir pull --ff-only
}

Set-Location $InstallDir

# Create venv & install requirements
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "==> Creating Python virtual environment..." -ForegroundColor Yellow
    python -m venv .venv
}
$venvPy = "$InstallDir\.venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip
if (Test-Path "requirements.txt") {
    & $venvPy -m pip install -r requirements.txt
}

# Write/update .env for Orpheus-FastAPI
$envContent = @"
ORPHEUS_API_URL=$LlmApiUrl
ORPHEUS_PORT=$Port
ORPHEUS_HOST=0.0.0.0
ORPHEUS_MAX_TOKENS=8192
ORPHEUS_TEMPERATURE=0.6
ORPHEUS_TOP_P=0.9
ORPHEUS_SAMPLE_RATE=24000
"@
Set-Content -Path ".env" -Value $envContent -Encoding UTF8

# Add Windows Firewall rule if running elevated (best effort)
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin) {
    $ruleName = "Metis Orpheus TTS ($Port)"
    if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
        Write-Host "==> Adding Windows Firewall rule for TCP $Port (Private/Domain)..." -ForegroundColor Yellow
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -Profile Private,Domain | Out-Null
    }
} else {
    Write-Host "    (Note: Run PowerShell as Administrator once if Windows Firewall blocks inbound TCP $Port.)" -ForegroundColor DarkYellow
}

Write-Host "==> Launching Orpheus-FastAPI on http://0.0.0.0:$Port ..." -ForegroundColor Green
$env:ORPHEUS_API_URL = $LlmApiUrl
$env:ORPHEUS_PORT = "$Port"
$env:ORPHEUS_HOST = "0.0.0.0"

if (Test-Path "app.py") {
    & $venvPy -m uvicorn app:app --host 0.0.0.0 --port $Port
} else {
    & $venvPy -m uvicorn main:app --host 0.0.0.0 --port $Port
}
