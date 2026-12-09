<#
.SYNOPSIS
  Stop and restart Threads Content Core backend (8001) and frontend (3000) services.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\restart_services.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\restart_services.ps1 -Build
  powershell -ExecutionPolicy Bypass -File .\scripts\restart_services.ps1 -Dev
  powershell -ExecutionPolicy Bypass -File .\scripts\restart_services.ps1 -StopOnly
#>

[CmdletBinding()]
param(
    [switch]$Build,
    [switch]$Dev,
    [switch]$StopOnly,
    [switch]$NoBrowser,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Threads - Local Backend (8001) & Frontend (3000) Manager" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

function Stop-PortProcesses {
    param([int[]]$Ports)
    foreach ($port in $Ports) {
        $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
        if ($conns) {
            $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
            foreach ($procId in $pids) {
                if ($procId -and $procId -gt 0) {
                    if ($DryRun) {
                        Write-Host "[DRY-RUN] Would stop PID $procId listening on port $port" -ForegroundColor Magenta
                    } else {
                        Write-Host "[STOP] Stopping PID $procId on port $port..." -ForegroundColor Yellow
                        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
                    }
                }
            }
        } else {
            Write-Host "[INFO] Port $port is free." -ForegroundColor DarkGray
        }
    }
    if (-not $DryRun) {
        Start-Sleep -Milliseconds 600
    }
}

# 1. Stop existing processes on 8001 & 3000
Stop-PortProcesses -Ports @(8001, 3000)

if ($StopOnly) {
    Write-Host "[OK] Backend and Frontend services stopped." -ForegroundColor Green
    exit 0
}

# 2. Pre-flight checks
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] Virtual environment Python not found at: $VenvPython" -ForegroundColor Red
    exit 1
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] npm not found in PATH. Please install Node.js 18+." -ForegroundColor Red
    exit 1
}

# 3. Optional frontend production build
$buildIdPath = Join-Path $FrontendDir ".next\BUILD_ID"
if (-not $Dev -and ($Build -or -not (Test-Path $buildIdPath))) {
    if ($DryRun) {
        Write-Host "[DRY-RUN] Would run: npm run build in $FrontendDir" -ForegroundColor Magenta
    } else {
        Write-Host "[BUILD] Building Next.js frontend..." -ForegroundColor Cyan
        Push-Location $FrontendDir
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally {
            Pop-Location
        }
    }
}

# 4. Launch Backend & Frontend in dedicated console windows
$backendCmd = "title Threads-Backend-8001 && `"$VenvPython`" -m uvicorn app.main:app --host 127.0.0.1 --port 8001"
$feScript = if ($Dev) { "npm run dev" } else { "npm run start" }
$frontendCmd = "title Threads-Frontend-3000 && $feScript"

if ($DryRun) {
    Write-Host "[DRY-RUN] Would start backend  : $backendCmd" -ForegroundColor Magenta
    Write-Host "[DRY-RUN] Would start frontend : $frontendCmd" -ForegroundColor Magenta
    exit 0
}

Write-Host "[START] Starting FastAPI Backend (http://127.0.0.1:8001)..." -ForegroundColor Green
Start-Process -FilePath "cmd.exe" -ArgumentList "/k", $backendCmd -WorkingDirectory $BackendDir | Out-Null

Write-Host "[START] Starting Next.js Frontend (http://127.0.0.1:3000)..." -ForegroundColor Green
Start-Process -FilePath "cmd.exe" -ArgumentList "/k", $frontendCmd -WorkingDirectory $FrontendDir | Out-Null

# 5. Wait for health checks
Write-Host "[WAIT] Waiting for services to become ready..." -ForegroundColor Cyan
$backendReady = $false
$frontendReady = $false
for ($i = 0; $i -lt 30; $i++) {
    if (-not $backendReady) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8001/health" -TimeoutSec 2
            if ($r.StatusCode -eq 200) { $backendReady = $true }
        } catch {}
    }
    if (-not $frontendReady) {
        try {
            $f = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:3000/" -TimeoutSec 2
            if ($f.StatusCode -eq 200) { $frontendReady = $true }
        } catch {}
    }
    if ($backendReady -and $frontendReady) { break }
    Start-Sleep -Milliseconds 700
}

Write-Host ""
if ($backendReady) {
    Write-Host "[OK] Backend  healthy : http://127.0.0.1:8001/docs" -ForegroundColor Green
} else {
    Write-Host "[WARN] Backend still starting, check Threads-Backend-8001 window." -ForegroundColor Yellow
}

if ($frontendReady) {
    Write-Host "[OK] Frontend healthy : http://127.0.0.1:3000" -ForegroundColor Green
} else {
    Write-Host "[WARN] Frontend still starting, check Threads-Frontend-3000 window." -ForegroundColor Yellow
}

if (-not $NoBrowser -and $frontendReady) {
    Start-Process "http://127.0.0.1:3000"
}
