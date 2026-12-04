# Contributing to Speakify

Thank you for helping improve **Speakify** (*Every Voice. Every Language. Understood.*)!

## Local Development Setup

### Backend (Python 3.12+ / Apple Silicon MLX or CPU Faster-Whisper)
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

### Frontend (Node 20+ / React + TypeScript + Vite)
```bash
cd frontend
npm ci
npm run dev
```

## Quality & Security Checks Before Opening a PR

1. **Backend lint & tests**:
   ```bash
   backend/.venv/bin/ruff check backend/app backend/tests backend/alembic
   cd backend && .venv/bin/pytest -q
   ```
2. **Dependency vulnerability scan**:
   ```bash
   backend/.venv/bin/pip-audit --desc
   ```
3. **Frontend typecheck, lint, build & unit tests**:
   ```bash
   cd frontend
   npx tsc -b --noEmit
   npm run lint
   npm run build
   npm test -- --run
   ```

## Engineering Guidelines
- Keep Speakify 100% functional without paid cloud APIs or mandatory subscriptions.
- Preserve existing SQLite local compatibility and Alembic migration safety.
- Never commit secrets, personal recordings, `.env` files, or `.jwt_secret` keys.
- Label any synthetic TTS or fixture benchmarks clearly (`[SYNTHETIC]`) separately from consented human recordings.
