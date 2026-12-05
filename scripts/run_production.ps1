<#
.SYNOPSIS
Run Speakify in Production Mode on Windows
#>
$ErrorActionPreference = "Stop"
$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RootDir

if (-not $env:SPEAKIFY_ENV) { $env:SPEAKIFY_ENV = "production" }
if ($env:SPEAKIFY_ENV -eq "production" -and ([string]::IsNullOrEmpty($env:SPEAKIFY_SECRET_KEY) -or $env:SPEAKIFY_SECRET_KEY -eq "speakify-local-dev-secret-change-in-production")) {
  Write-Error "Set `$env:SPEAKIFY_SECRET_KEY to a strong random secret before running in production mode."
}

Write-Host "[1/3] Applying Alembic migrations & building frontend..." -ForegroundColor Cyan
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
Pop-Location

Push-Location frontend
npm run build
Pop-Location

Write-Host "[2/3] Starting Speakify API..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath "backend\.venv\Scripts\uvicorn.exe" `
  -ArgumentList "app.main:app --host 127.0.0.1 --port 8000 --workers 1" `
  -WorkingDirectory "backend" -PassThru -NoNewWindow

try {
  Write-Host "[3/3] Starting static preview server on http://127.0.0.1:4173..." -ForegroundColor Cyan
  Push-Location frontend
  npm run preview -- --host 127.0.0.1 --port 4173
} finally {
  if ($BackendProc -and -not $BackendProc.HasExited) {
    Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
  }
}
