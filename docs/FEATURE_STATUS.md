# Speakify Feature Status Matrix

Status Legend: `Planned` | `In progress` | `Implemented` | `Tested` | `Blocked`

| ID | Feature / Capability | Version | Status | Independent Verification Notes |
|---|---|---|---|---|
| F0 | Authentication, Bcrypt, PyJWT (`0` CVEs) & Isolation | V1+V2 | Tested | Pytest + `pip-audit --desc` (0 CVEs after PyJWT migration) + Browser E2E |
| F1 | Real-Time Speech-to-Text, Bounded Queue & WS Tickets | V1+V2 | Tested | Single-use 60s WS tickets (`POST /api/auth/ws-ticket`), backpressure & reconnect tested; **manual physical mic test required** |
| F2 | Constrained Multilingual ID, Hysteresis & Script Protection | V2 (Phase A) | Tested | Enforced `single`/`constrained_multi`/`unrestricted` decoding, Indic family prior, Urdu/Cyrillic/CJK rejection (`0.0%` wrong-lang & unexpected-script on M4 fixtures) + silence hallucination suppression |
| F3 | Hybrid Inference Engine (`Fast`, `Balanced`, `Precision`, `Fixed`) | V2 (Phase A) | Tested | Pause-aligned dynamic segmentation, M4 MLX (`small` vs `large-v3-turbo-q4`) & Pytest ablation verified |
| F4 | Smart Session Setup Modal & 7 Templates | V2 (Phase A) | Tested | Templates, language constraints, defaults (`en`, `balanced`, translation `Off`) & active config bar verified in Browser E2E + Vitest |
| F5 | Pre-Session Mic Diagnostics & WAV ASR Check | V2 (Phase A) | Tested | Live dBFS/SNR/clipping UI + `POST /api/audio/test-transcribe` endpoint verified in Pytest |
| F6 | Alembic Migrations, PostgreSQL `asyncpg`, `/api/ready`, Demo Mode & Proxies | V2 (Phase B) | Tested | Idempotent SQLite + PostgreSQL Alembic migrations, `/api/ready`, Demo Mode HTTP 403 upload blocks, Caddy/Nginx configs |
| F7 | Live Important Info, Decision Log & Catch Me Up | V2 (Phase C) | Tested | Live WS extraction + CRUD triage + 1m/5m/10m Catch Me Up tested in Pytest |
| F8 | Smart Bookmarks, Interactive Timeline & Workspace / `.ics` | V2 (Phase C) | Tested | Bookmarks, timeline aggregation, agenda/workspace notes, `.ics` export & Session Comparison verified in Pytest + Browser E2E |
| F9 | Transcript Correction History, Revert & Opt-In Dataset | V2 (Phase C) | Tested | Full revision audit log, revert action, and JSONL export (explicitly non-auto-retraining) verified |
| F10 | Intelligent Study Mode (Notes, Flashcards, Practice Qs, MD/PDF) | V2 (Phase C) | Tested | Topic summaries, flashcards, AI-labeled practice questions, MD & `%PDF` export verified in Pytest + Browser E2E |
| F11 | Speaker Diarization Guards, Calibration & Per-Speaker Stats | V2 (Phase C) | Tested | `<0.65s` guard prevents spurious profiles; consent-gated voice calibration & turn/share stats verified |
| F12 | Guarded Multilingual RAG + Retrieval Evaluation | V2 (Phase C) | Tested | Prompt-injection `<untrusted_transcript_data>` delimiters + `GET /api/rag/evaluate` (Recall@k / MRR@k) verified |
| F13 | Accessibility Mode (Reduced Motion, Large Text, Speaker Shapes) | V1+V2 | Tested | Color-independent speaker glyphs, WCAG focus rings, Reduced Motion & Large Text presets verified in Vitest + Browser E2E |
| F14 | Expanded Benchmarking Lab & Setup Wizard | V2 (Phase D) | Tested | `wrong_language_rate`, `unexpected_script_rate`, `compute_overlap_precision_recall`, 3-step Setup Wizard verified in Pytest + Browser E2E |
