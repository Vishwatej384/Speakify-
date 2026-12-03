#!/usr/bin/env bash
set -euo pipefail

echo "=== Speakify macOS Setup ==="
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f ".env" ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

echo "[1/4] Setting up Python virtual environment..."
python3 -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip
backend/.venv/bin/pip install -r backend/requirements.txt

echo "[2/4] Installing frontend dependencies..."
(cd frontend && npm install)

echo "[3/4] Checking hardware profile..."
(cd backend && .venv/bin/python -c "from app.config import detect_hardware; print(detect_hardware().to_dict())")

echo "[4/4] Setup complete! Run ./scripts/download_models.py to pre-cache speech/embedding models, then ./scripts/run_dev.sh"
