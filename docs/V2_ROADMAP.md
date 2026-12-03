# Speakify V2 — Prioritized Engineering Upgrade Roadmap

## Phase A — Critical Accuracy Fixes (Priority 1)
- [x] Diagnose Urdu/unrelated-script hallucinations (unconstrained `auto` language ID on short/noisy chunks + missing unexpected-script detection + default `auto` user setting)
- [ ] Constrained multilingual language identification (Whisper SOT probability filtering over `expected_languages`, primary language prior, hysteresis tracker)
- [ ] Unexpected-script detection (Arabic/Urdu, Cyrillic, CJK, Hangul, unrequested Indic scripts) & constrained fallback reprocessing
- [ ] Silence hallucination filtering (VAD speech-frame ratio + `no_speech_prob` + logprob + hallucination phrase guard)
- [ ] Default new users to English (`en`) transcription with translation disabled (`null`)
- [ ] Hybrid Inference Engine modes: `Fast`, `Balanced`, `Precision` (retaining `fixed` baseline) + Apple M4 quantized MLX evaluation
- [ ] Smart Session Configuration Modal + 7 customizable session templates + active config bar
- [ ] Pre-Session Microphone & Audio Quality Diagnostics (live dBFS, noise floor, SNR, clipping, VAD, actionable warnings, local 5s test-clip record/playback/verify)
- [ ] Phase A speech regression tests (EN-only, TE-only, TE-EN code-switching, unexpected Urdu script recovery, silence hallucination rejection, translation isolation)

## Phase B — Engineering Reliability & Security (Priority 2)
- [ ] Short-lived single-use WebSocket connection tickets (`POST /api/auth/ws-ticket`) replacing long-lived JWTs in WS URLs
- [ ] Alembic versioned database migrations preserving existing SQLite data + PostgreSQL driver (`asyncpg`) + `pip-audit` / dependency pinning
- [ ] Security & privacy audit (prompt-injection sanitization, log redaction, path traversal guards, accurate SQLite at-rest wording)
- [ ] Configurable `VITE_API_BASE_URL` / `VITE_WS_BASE_URL`, `/api/ready` readiness probe, Public Demo Mode vs Full Local Mode, reverse proxy docs
- [ ] CI enhancements (backend Ruff + Pytest + `pip-audit`, frontend `npm ci` + `tsc` + ESLint + Vitest + Playwright browser E2E)

## Phase C — Meaningful User Features (Priority 3)
- [ ] Live Important Information panel (confirm/reject/edit extracted tasks, dates, amounts, commitments, questions)
- [ ] Intelligent Decision Log (separate from Action Items: requirements, deadline changes, tech choices, approved/rejected, unresolved; confirm/edit)
- [ ] Real-Time "Catch Me Up" (1m / 5m / 10m / custom range non-blocking summary with citations)
- [ ] Smart Bookmarks & Interactive Session Timeline (manual + auto-suggested bookmarks, notes, speaker turns, language switches, decisions, tasks)
- [ ] Transcript Correction & Opt-In Feedback Dataset (word/segment/speaker/language correction, history + revert, consented correction export, no false retraining claims)
- [ ] Improved Speaker Diarization (min speech duration, optional SpeechBrain/ECAPA or calibrated clustering evaluation, consent-based speaker calibration, per-speaker duration/turn/language stats)
- [ ] Multilingual RAG Prompt-Injection Guardrails + Retrieval Evaluation
- [ ] Intelligent Study Mode (notes, topic summaries, definitions, formulas, flashcards, practice questions clearly distinguished from lecture facts, PDF/Markdown export)
- [ ] Meeting Workspace enhancements (agenda, shared notes, participant roles, `.ics` calendar export with explicit user confirmation)
- [ ] Session Comparison view
- [ ] Accessibility enhancements (reduced motion, high-contrast & large-text presets, color-independent speaker labels, automated + manual WCAG 2.2 AA audit)

## Phase D — Evaluation, Benchmarking & GitHub Polish (Priority 4)
- [ ] Expanded Benchmarking Lab (wrong-language rate, unexpected-script rate, overlap precision/recall, synthetic vs consented separation, held-out vs calibration split)
- [ ] First-time Hardware & Model Setup Wizard + Onboarding UX
- [ ] Real screenshots, updated README (actual repo URL, diagrams, benchmarks, changelog, roadmap, contributing, security docs), remove `tsconfig.tsbuildinfo`, clean `.gitignore`
- [ ] Final verification & browser E2E suite
