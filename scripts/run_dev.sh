#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BACKEND_PORT="${SPEAKIFY_PORT:-8000}"
FRONTEND_PORT="${SPEAKIFY_FRONTEND_PORT:-5173}"

check_port() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1 && lsof -i :"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "ERROR: Port $port is already in use. Stop the existing process or choose another port."
    exit 1
  fi
}

check_port "$BACKEND_PORT"
check_port "$FRONTEND_PORT"

if [[ ! -x "backend/.venv/bin/uvicorn" ]]; then
  echo "ERROR: Backend venv missing. Run ./scripts/setup_macos.sh or ./scripts/setup_linux.sh first."
  exit 1
fi

cleanup() {
  trap - EXIT INT TERM
  kill 0 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting Speakify Backend (http://127.0.0.1:${BACKEND_PORT})..."
(cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" --reload) &

for _ in $(seq 1 25); do
  if curl -fsS "http://127.0.0.1:${BACKEND_PORT}/api/ready" >/dev/null 2>&1; then
    echo "Backend readiness check passed (/api/ready -> 200 OK)."
    break
  fi
  sleep 0.5
done

echo "Starting Speakify Frontend (http://localhost:${FRONTEND_PORT})..."
(cd frontend && npm run dev -- --port "$FRONTEND_PORT") &

wait
