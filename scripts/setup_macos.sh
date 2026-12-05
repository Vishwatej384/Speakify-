#!/usr/bin/env bash
set -euo pipefail

echo "=== Speakify V3 macOS Setup ==="
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: Python 3.12+ is required. Install from https://www.python.org or Homebrew (brew install python)."
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: Node.js / npm is required. Install from https://nodejs.org or Homebrew (brew install node)."
  exit 1
fi

if [[ ! -f ".env" && -f ".env.example" ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

ARCH="$(uname -m)"
REQ_FILE="backend/requirements-cpu.txt"
if [[ "$ARCH" == "arm64" ]]; then
  REQ_FILE="backend/requirements-apple.txt"
  echo "Detected Apple Silicon ($ARCH) -> installing MLX Metal + CPU bundle."
else
  echo "Detected Intel Mac ($ARCH) -> installing cross-platform CPU int8 bundle (no MLX/CUDA needed)."
fi

echo "[1/5] Setting up Python virtual environment..."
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

echo "[4/5] Verifying detected hardware profile..."
(cd backend && .venv/bin/python -c "from app.config import detect_hardware; h=detect_hardware(); print(f'Backend={h.recommended_backend} Model={h.recommended_model} RAM={h.ram_total_gb}GB Backends={h.available_backends}')")

echo "[5/5] Setup complete!"
echo "Next: backend/.venv/bin/python scripts/download_models.py --asr-model small && ./scripts/run_dev.sh"
