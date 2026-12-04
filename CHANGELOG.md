# Changelog

All notable changes to **Speakify** are documented in this file.

## [2.0.0] — Speakify V2 (Accuracy, Reliability, Intelligence & Deployment Upgrade)

### Phase A — Speech Accuracy & Session Control
- Fixed unrelated-language / Urdu hallucinations on English speech via explicit session language locking, constrained multilingual ID (`single` | `constrained_multi` | `unrestricted`), `LanguageHysteresisTracker` with Indic acoustic prior, unexpected Unicode script detection + automatic primary-language recovery, and silence hallucination suppression.
- Upgraded `AdaptiveInferenceEngine` to the Hybrid Inference Engine (`fast`, `balanced`, `precision`, and internal `fixed` benchmark baseline).
- Defaulted new accounts & sessions to explicit English (`en`), `balanced` mode, and live translation disabled (`null`), while remembering profile preferences.
- Added Smart Session Configuration modal with 7 domain templates (`College Lecture`, `Project Meeting`, `Interview Practice`, `Corporate Meeting`, `Multilingual Conversation`, `Accessibility Captions`, `Conference / Seminar`).
- Added Pre-Session Microphone Diagnostics modal & `POST /api/audio/test-transcribe` measuring live RMS dBFS, noise floor, SNR, clipping, and constrained ASR output.

### Phase B — Engineering Reliability & Security
- Added single-use, 60-second short-lived WebSocket connection tickets (`POST /api/auth/ws-ticket`) consumed by `/ws/transcribe/{session_id}` and `/ws/rooms/{room_code}` so long-lived JWTs are avoided in browser WebSocket URLs.
- Replaced `python-jose` + `ecdsa` (remediating `PYSEC-2026-4298` and `PYSEC-2026-1325`) with `PyJWT[crypto]` (`pip-audit --desc`: 0 known vulnerabilities).
- Added Alembic async migration support (`backend/alembic/`) compatible with SQLite and PostgreSQL (`asyncpg`).
- Added `GET /api/ready` readiness probe, Public Demo Mode vs Full Local Mode guards (`SPEAKIFY_DEPLOYMENT_MODE`), `VITE_API_BASE_URL`/`VITE_WS_BASE_URL` frontend configuration, `deploy/Caddyfile`, `deploy/nginx.conf`, and upgraded CI checks.

### Phase C — Live Intelligence, Study Mode, Workspace & Accessibility
- Added Live Important Info extraction & confirm/reject triage, dedicated Decision Log, and non-blocking Real-Time Catch Me Up (1m/5m/10m/custom).
- Added Smart Bookmarks, Interactive Event Timeline, Transcript Correction History with Revert & opt-in JSONL dataset export, Speaker Statistics + consent-based voice calibration + `<0.65s` short-segment diarization guard.
- Added Intelligent Study Mode (topic summaries, definitions, formulas, interactive flashcards, labeled practice questions, MD/PDF export), Shared Meeting Workspace Notes & Agenda, explicit `.ics` calendar export, and side-by-side Session Comparison.
- Hardened Multilingual RAG against prompt injection (`<untrusted_transcript_data>` delimiters & sanitizer) and added `rag_eval.py` (Recall@k / MRR@k).
- Added color-independent speaker shape glyphs, Reduced Motion toggle, and Large Text accessibility preset.

### Phase D — Evaluation, Onboarding & Verification
- Added V2 Benchmarking metrics (`wrong_language_rate`, `unexpected_script_rate`, `hallucinations_filtered`, `fast_vs_balanced_vs_precision`, `compute_overlap_precision_recall`).
- Added 3-step First-Time Onboarding Setup Wizard checking hardware & mic readiness.
- Verified with expanded backend pytest suite, frontend Vitest suite, Ruff, ESLint, `tsc -b`, `pip-audit`, and live browser E2E verification.
