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

## Hosting Considerations
- Continuous local Whisper/MLX speech inference requires substantial CPU/RAM and is best run locally on the user's machine or a self-hosted workstation.
- For public product demos, the React frontend can be hosted on any static host (Vercel/Netlify/GitHub Pages) while users point it to their own local Speakify backend or explore the clearly labeled `[DEMO SAMPLE]` sessions.
