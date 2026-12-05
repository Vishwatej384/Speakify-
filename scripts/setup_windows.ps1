<#
.SYNOPSIS
Speakify V3 Windows PowerShell Setup (CPU & optional NVIDIA CUDA)
#>
param(
  [switch]$Minimal
)

$ErrorActionPreference = "Stop"
Write-Host "=== Speakify V3 Windows Setup ===" -ForegroundColor Cyan

$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RootDir

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Error "Python 3.12+ is required. Install from https://www.python.org/downloads/."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
  Write-Error "Node.js 20+ and npm are required. Install from https://nodejs.org/."
}

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
  Copy-Item ".env.example" ".env"
  Write-Host "Created .env from .env.example"
}

$ReqFile = "backend\requirements-cpu.txt"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  $ReqFile = "backend\requirements-cuda.txt"
  Write-Host "NVIDIA GPU detected -> installing CUDA + CPU fallback bundle." -ForegroundColor Green
} else {
  Write-Host "Using cross-platform CPU int8 bundle (Intel/AMD laptop compatible)." -ForegroundColor Yellow
}

Write-Host "[1/5] Creating Python virtual environment..."
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\pip.exe install -r $ReqFile
if (-not $Minimal) {
  .\backend\.venv\Scripts\pip.exe install -r backend\requirements-optional-ai.txt
}

Write-Host "[2/5] Running Alembic database migrations..."
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
Pop-Location

Write-Host "[3/5] Installing frontend packages..."
Push-Location frontend
npm ci
Pop-Location

Write-Host "[4/5] Verifying detected hardware..."
Push-Location backend
.\.venv\Scripts\python.exe -c "from app.config import detect_hardware; h=detect_hardware(); print(f'Backend={h.recommended_backend} Model={h.recommended_model} RAM={h.ram_total_gb}GB Backends={h.available_backends}')"
Pop-Location

Write-Host "[5/5] Setup complete! Start Speakify with .\scripts\run_dev.ps1" -ForegroundColor Green
