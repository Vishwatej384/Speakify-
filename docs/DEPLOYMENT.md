# Troubleshooting & Deployment Guide

## Common Issues on macOS
1. **Microphone Permission Denied**:
   - Grant microphone access to your browser in *System Settings → Privacy & Security → Microphone*.
   - Ensure you are accessing the frontend via `http://localhost:5173` (or `https://` for LAN rooms; browsers restrict `getUserMedia` on insecure non-localhost HTTP origins).
2. **MLX Metal Fallback in Headless/Sandboxed Shells**:
   - In sandboxed terminals, Metal GPU access may be restricted; Speakify automatically falls back to `faster-whisper` (`int8` CPU). When launched natively in macOS Terminal/iTerm, `mlx-whisper` activates automatically on Apple Silicon.
3. **Local Translation Shows "Model Not Available"**:
   - Live transcription works without translation models. To enable local translation, either run `backend/.venv/bin/python scripts/download_models.py --translation` or start Ollama locally (`ollama serve` + `ollama pull llama3.2`).
4. **Audio File Decoding Errors**:
   - PyAV (`av`) ships bundled FFmpeg codecs; for exotic containers, install system FFmpeg via `brew install ffmpeg`.

## Native macOS Deployment (Recommended for Apple Silicon Acceleration)
```bash
./scripts/setup_macos.sh
backend/.venv/bin/python scripts/download_models.py --asr-model small --embeddings
./scripts/run_dev.sh
```
Open `http://localhost:5173`.

## Docker Deployment (Portable CPU / Linux)
```bash
docker compose up --build
```
Frontend: `http://localhost:3000`, Backend API: `http://localhost:8000`.

## Hosting Considerations & V2 Production Architecture
- **Deployment Modes**:
  - `SPEAKIFY_DEPLOYMENT_MODE=local` (default): Full microphone streaming, file uploads, optional consented WAV storage, and full Intelligence/Study tools.
  - `SPEAKIFY_DEPLOYMENT_MODE=demo`: Read-only Public Demo Mode rejecting uploaded audio files and persistent recording storage with HTTP `403`.
- **Configurable Frontend Origins**: Build frontend with `VITE_API_BASE_URL=https://api.example.org` and `VITE_WS_BASE_URL=wss://api.example.org` when hosting static UI separately from the backend.
- **Database Migrations & PostgreSQL**:
  - SQLite works out of the box with WAL mode (`alembic upgrade head` is idempotent).
  - For PostgreSQL, set `SPEAKIFY_DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/speakify` and run `backend/.venv/bin/alembic upgrade head`.
- **Reverse Proxy Templates & Readiness Probe**:
  - Use [deploy/Caddyfile](../deploy/Caddyfile) (automatic HTTPS + WebSockets) or [deploy/nginx.conf](../deploy/nginx.conf) (WebSocket `Upgrade` headers + SPA fallback).
  - Point health checks at `GET /api/ready` (`200 OK` when DB & ASR backend are ready, `503` otherwise).
- **Security**: In `SPEAKIFY_ENV=production`, a non-default `SPEAKIFY_SECRET_KEY` (>=16 chars) is enforced, and live WebSockets authenticate via short-lived single-use tickets from `POST /api/auth/ws-ticket`.
