#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export SPEAKIFY_ENV="${SPEAKIFY_ENV:-production}"
if [[ "$SPEAKIFY_ENV" == "production" && ( -z "${SPEAKIFY_SECRET_KEY:-}" || "${SPEAKIFY_SECRET_KEY:-}" == "speakify-local-dev-secret-change-in-production" ) ]]; then
  echo "ERROR: In production mode, export a strong random SPEAKIFY_SECRET_KEY (>=32 chars)."
  exit 1
fi

cleanup() {
  trap - EXIT INT TERM
  kill 0 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[1/3] Running database migrations & building frontend..."
(cd backend && .venv/bin/alembic upgrade head)
(cd frontend && npm run build)

echo "[2/3] Starting Speakify production API on 127.0.0.1:${SPEAKIFY_PORT:-8000}..."
(cd backend && .venv/bin/uvicorn app.main:app --host "${SPEAKIFY_HOST:-127.0.0.1}" --port "${SPEAKIFY_PORT:-8000}" --workers 1) &

echo "[3/3] Starting static preview UI on port ${SPEAKIFY_FRONTEND_PORT:-4173}..."
(cd frontend && npm run preview -- --host 127.0.0.1 --port "${SPEAKIFY_FRONTEND_PORT:-4173}") &

wait
