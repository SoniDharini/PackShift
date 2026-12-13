# Start PackShift API on 127.0.0.1:8000 (Windows PowerShell).
param(
    [switch]$Restart
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "No .venv found. Create it first:"
    Write-Host "  python -m venv .venv"
    Write-Host "  .\.venv\Scripts\python -m pip install -r requirements.txt"
    exit 1
}

$healthUrl = "http://127.0.0.1:8000/health"

function Stop-PortListener {
    param([int]$Port)
    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $conns) { return }
    $listenerPid = @($conns | Select-Object -ExpandProperty OwningProcess -Unique)
    foreach ($procId in $listenerPid) {
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        Write-Host "Stopping PID $procId ($($proc.ProcessName)) on port $Port ..."
        Stop-Process -Id $procId -Force -ErrorAction Stop
    }
    Start-Sleep -Seconds 1
}

if ($Restart) {
    Stop-PortListener -Port 8000
} else {
    try {
        $r = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
        if ($r.status -eq "ok") {
            Write-Host "PackShift API is already running at $healthUrl"
            Write-Host "To replace it with this venv server, run: .\run.ps1 -Restart"
            exit 0
        }
    } catch {
        # not running or not our app
    }

    $conn = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $listenerPid = ($conn | Select-Object -First 1).OwningProcess
        $proc = Get-Process -Id $listenerPid -ErrorAction SilentlyContinue
        Write-Host "Port 8000 is in use (PID $listenerPid, $($proc.ProcessName))."
        Write-Host "Either use the running API ($healthUrl) or free the port:"
        Write-Host "  .\run.ps1 -Restart"
        Write-Host "  Stop-Process -Id $listenerPid -Force"
        exit 1
    }
}

Write-Host "Starting uvicorn on http://127.0.0.1:8000 ..."
& $python -m uvicorn main:app --host 127.0.0.1 --port 8000