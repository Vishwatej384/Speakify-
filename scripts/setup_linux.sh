#!/usr/bin/env bash
set -euo pipefail

echo "=== Speakify V3 Linux Setup ==="
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: Python 3.12+ is required."
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: Node.js / npm is required."
  exit 1
fi

if [[ ! -f ".env" && -f ".env.example" ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

REQ_FILE="backend/requirements-cpu.txt"
if command -v nvidia-smi >/dev/null 2>&1; then
  REQ_FILE="backend/requirements-cuda.txt"
  echo "Detected NVIDIA GPU -> installing CUDA + CPU fallback bundle."
else
  echo "No NVIDIA GPU detected -> installing CPU-only int8 bundle (works on Intel/AMD laptops)."
fi

echo "[1/5] Creating Python virtual environment..."
python3 -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip
backend/.venv/bin/pip install -r "$REQ_FILE"
if [[ "${1:-}" != "--minimal" ]]; then
  backend/.venv/bin/pip install -r backend/requirements-optional-ai.txt
fi

echo "[2/5] Running Alembic database migrations..."
(cd backend && .venv/bin/alembic upgrade head)

echo "[3/5] Installing frontend dependencies..."
(cd frontend && npm ci)

echo "[4/5] Checking hardware profile..."
(cd backend && .venv/bin/python -c "from app.config import detect_hardware; h=detect_hardware(); print(f'Backend={h.recommended_backend} Model={h.recommended_model} GPU={h.gpu_name} Backends={h.available_backends}')")

echo "[5/5] Setup complete! Run ./scripts/run_dev.sh to start Speakify."
