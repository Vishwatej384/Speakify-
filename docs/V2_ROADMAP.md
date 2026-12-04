# Speakify V2 — Prioritized Engineering Upgrade Roadmap

## Phase A — Critical Accuracy Fixes (Completed & Verified)
- [x] Diagnose Urdu/unrelated-script hallucinations (unconstrained `auto` language ID on short/noisy chunks + missing unexpected-script detection + default `auto` user setting)
- [x] Constrained multilingual language identification (Whisper SOT probability filtering over `expected_languages`, Indic acoustic family prior, `LanguageHysteresisTracker`)
- [x] Unexpected-script detection (Arabic/Urdu, Cyrillic, CJK, Hangul, unrequested Indic scripts) & constrained fallback recovery
- [x] Silence hallucination filtering (VAD speech-frame ratio + `no_speech_prob` + logprob + hallucination phrase guard)
- [x] Default new users to English (`en`) transcription with translation disabled (`null`)
- [x] Hybrid Inference Engine modes: `Fast`, `Balanced`, `Precision` (retaining `fixed` baseline) + Apple M4 quantized MLX evaluation
- [x] Smart Session Configuration Modal + 7 customizable session templates + active config bar
- [x] Pre-Session Microphone & Audio Quality Diagnostics (live dBFS, noise floor, SNR, clipping, VAD, actionable warnings, local WAV test-clip verify)
- [x] Phase A speech regression tests

## Phase B — Engineering Reliability & Security (Completed & Verified)
- [x] Short-lived single-use WebSocket connection tickets (`POST /api/auth/ws-ticket`) replacing long-lived JWTs in browser WS URLs
- [x] Alembic versioned database migrations (`0001_v2_schema`, `0002_v2_phase_c`) preserving existing SQLite data + PostgreSQL `asyncpg` + `PyJWT` CVE remediation (`pip-audit`: 0 known CVEs)
- [x] Security & privacy audit (prompt-injection sanitization, accurate SQLite unencrypted-at-rest disclosure)
- [x] Configurable `VITE_API_BASE_URL` / `VITE_WS_BASE_URL`, `/api/ready` readiness probe, Public Demo Mode vs Full Local Mode, `deploy/Caddyfile` & `deploy/nginx.conf`
- [x] CI enhancements (Ruff, `pip-audit`, Alembic migration verify, Pytest, `tsc -b`, ESLint, Vite build, Vitest)

## Phase C — Meaningful User Features (Completed & Verified)
- [x] Live Important Information panel (confirm/reject/edit tasks, dates, amounts, commitments, questions)
- [x] Intelligent Decision Log (separate `decisions` table/UI from Action Items; confirm/reject/edit)
- [x] Real-Time "Catch Me Up" (1m / 5m / 10m / custom range non-blocking summary with citations)
- [x] Smart Bookmarks & Interactive Session Timeline (speaker turns, language switches, overlaps, bookmarks, decisions, tasks)
- [x] Transcript Correction & Opt-In Feedback Dataset (`transcript_revisions`, revert, consented JSONL export, honest non-retraining notice)
- [x] Improved Speaker Diarization (`<0.65s` min duration guard, consent-based speaker calibration, per-speaker duration/turn/language stats)
- [x] Multilingual RAG Prompt-Injection Guardrails + Retrieval Evaluation (`rag_eval.py`)
- [x] Intelligent Study Mode (notes, topic summaries, definitions, formulas, flashcards, labeled practice questions, MD/PDF export)
- [x] Meeting Workspace enhancements (agenda, shared notes, explicit `.ics` calendar export)
- [x] Session Comparison view (`CompareSessionsModal` + `GET /api/sessions/compare`)
- [x] Accessibility enhancements (reduced motion, large-text preset, high-contrast theme, color-independent speaker glyphs)

## Phase D — Evaluation, Benchmarking & GitHub Polish (Completed & Verified)
- [x] Expanded Benchmarking Lab (`wrong_language_rate`, `unexpected_script_rate`, `compute_overlap_precision_recall`, `fast_vs_balanced_vs_precision`)
- [x] First-time Hardware & Model Setup Wizard + Onboarding UX (`OnboardingWizard.tsx`)
- [x] Real screenshots, updated README (`https://github.com/Vishwatej384/Speakify-`), CHANGELOG, CONTRIBUTING, SECURITY docs, clean `.gitignore`
- [x] Full backend, frontend & live browser E2E verification completed
