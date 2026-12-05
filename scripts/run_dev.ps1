<#
.SYNOPSIS
Start Speakify Backend + Frontend in Development Mode on Windows
#>
$ErrorActionPreference = "Stop"
$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RootDir

if (-not (Test-Path "backend\.venv\Scripts\uvicorn.exe")) {
  Write-Error "Backend virtual environment missing. Run .\scripts\setup_windows.ps1 first."
}

$Port8000 = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($Port8000) { Write-Error "Port 8000 is already in use." }
$Port5173 = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
if ($Port5173) { Write-Error "Port 5173 is already in use." }

Write-Host "Starting Speakify Backend on http://127.0.0.1:8000..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath "backend\.venv\Scripts\uvicorn.exe" `
  -ArgumentList "app.main:app --host 127.0.0.1 --port 8000 --reload" `
  -WorkingDirectory "backend" -PassThru -NoNewWindow

try {
  for ($i = 0; $i -lt 30; $i++) {
    try {
      $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/ready" -TimeoutSec 2
      if ($resp.status -eq "ready") {
        Write-Host "Backend ready ($($resp.asr.backend) / $($resp.asr.model))." -ForegroundColor Green
        break
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }

  Write-Host "Starting Speakify Frontend on http://localhost:5173..." -ForegroundColor Cyan
  Push-Location frontend
  npm run dev -- --port 5173
} finally {
  if ($BackendProc -and -not $BackendProc.HasExited) {
    Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
  }
}
