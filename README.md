# Speakify V2

**Every Voice. Every Language. Understood.**

Repository: https://github.com/Vishwatej384/Speakify-

Speakify is a privacy-focused, local-first, real-time multilingual speech intelligence and accessibility platform built for Indian college classrooms, corporate meetings, technical interviews, multilingual conferences, and deaf/hard-of-hearing accessibility.

> Speakify runs local speech recognition (`mlx-whisper` on Apple Silicon / `faster-whisper` on CPU), Silero VAD, spectral noise suppression, constrained multilingual language identification, speaker diarization, semantic FAISS RAG, and Hybrid Adaptive inference directly on your machine with **zero paid cloud APIs or mandatory subscriptions**.

---

## Key Capabilities (Speakify V2)

- **Constrained Language ID & Script Protection**:
  - Defaults new accounts & sessions to **English (`en`)** with live translation disabled (`Off`).
  - Supports **Single-Language Lock**, **Constrained Multilingual Mode** (e.g., `en` + `te` with `LanguageHysteresisTracker` + South-Asian Indic acoustic prior), and optional **Unrestricted Auto**.
  - Detects unexpected Unicode blocks (Arabic/Urdu, Cyrillic, CJK, Hangul, unselected Indic scripts) and automatically recovers using the session's primary language constraint (`task="transcribe"` always enforced).
  - Filters Whisper silence/noise hallucinations before emitting captions.
- **Hybrid Inference Engine (`Fast`, `Balanced`, `Precision` + internal `Fixed` baseline)**:
  - **Fast**: Low-latency (`1.1s`) preliminary turns (`beam=1`).
  - **Balanced**: Pause-aligned segmentation (`2.3s` nominal) adapting dynamically to queue depth, SNR, CPU/RAM load, and selective reprocessing.
  - **Precision**: Extended VAD-aligned context windows (`3.5s`, `beam=4`).
- **Smart Session Configuration & Pre-Session Microphone Diagnostics**:
  - Domain setup modal with **7 customizable templates** (*College Lecture*, *Project Meeting*, *Interview Practice*, *Corporate Meeting*, *Multilingual Conversation*, *Accessibility Captions*, *Conference / Seminar*).
  - Live Web Audio diagnostics + `POST /api/audio/test-transcribe` measuring RMS dBFS, peak dBFS, noise floor, SNR, clipping ratio, actionable warnings, and 4s test-clip ASR verification.
- **Live & Post-Session Intelligence**:
  - **Live Important Info & Dedicated Decision Log** with confirm/reject triage.
  - **Non-blocking Real-Time "Catch Me Up"** (`1m` / `5m` / `10m` / custom range).
  - **Smart Bookmarks & Interactive Timeline** (speaker turns, language switches, overlaps, bookmarks, decisions, action items).
  - **Transcript Correction History & Opt-In Dataset Export** (`JSONL` export without false auto-retraining claims).
  - **Intelligent Study Mode** (notes, topic summaries, definitions, formulas, interactive flashcards, clearly labeled practice questions, `MD` & `PDF` export).
  - **Shared Meeting Workspace & Explicit `.ics` Calendar Export** + side-by-side **Session Comparison**.
- **Hardened Security & Deployment Readiness**:
  - Short-lived single-use WebSocket connection tickets (`POST /api/auth/ws-ticket`) keeping long-lived JWTs out of WS query strings.
  - Salted `bcrypt` passwords, `PyJWT` (`0` CVEs verified via `pip-audit`), `GET /api/ready` readiness probe, Alembic schema migrations (SQLite WAL + PostgreSQL `asyncpg` compatible), Public Demo vs Local deployment mode, and `deploy/Caddyfile` & `deploy/nginx.conf`.
- **WCAG 2.2 AA Accessibility**: Fullscreen caption stage, live font scaling, High-Contrast / Dark / Light themes, Reduced Motion & Large Text toggles, and color-independent speaker shape glyphs (`●`, `▲`, `■`, `◆`, `★`, `✚`).

---

## System Architecture

```mermaid
flowchart TD
    A[Browser Microphone - Web Audio API] -->|WS Ticket Auth + PCM16 16kHz| B[FastAPI WebSocket Gateway]
    B --> C[BoundedAudioQueue max=64]
    C --> D[High-Pass + NoiseReduce + Silero VAD]
    D --> E[Hybrid Inference Engine: Fast / Balanced / Precision]
    E -->|Constrained Lang ID + Hysteresis| F[Apple Silicon MLX or Faster-Whisper]
    F --> G[Unexpected-Script & Silence Hallucination Guard]
    G --> H[Transcript Stabilizer + Diarizer + Live Fact/Decision Extractor]
    H --> I[(SQLite WAL / PostgreSQL via Alembic)]
    H --> J[Multi-Device Live Room Broadcaster + QR]
    H -->|Async Non-Blocking| K[Local NLLB / Ollama Translator]
    I --> L[Guarded FAISS + SentenceTransformer RAG / Study Mode / Catch-Up]
```

---

## Measured Apple M4 Benchmarks (`[SYNTHETIC · HELD-OUT]` TTS Fixtures)

Executed natively on **Apple M4 (16 GB RAM)** with Metal GPU acceleration (`mlx-whisper`, warm weights) via `app.analytics.benchmark.run_pipeline_benchmark`:

| Experiment (`en_demo_fixture` / `te_en_code_switched`) | Model | WER | Raw WER | CER | Wrong Lang Rate | Unexp. Script Rate | ASR Inf (Med) | E2E Cap (Med) | RTF |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| English Quiet (`fixed`) | `mlx small` | 5.88% | 23.53% | 3.45% | **0.0%** | **0.0%** | 455.9 ms | 494.2 ms | 0.509x |
| English Quiet (`fast`) | `mlx small` | 5.88% | 23.53% | 3.45% | **0.0%** | **0.0%** | 440.0 ms | 1233.1 ms | 1.469x |
| English Quiet (`balanced`) | `mlx small` | 11.76% | 17.65% | 4.60% | **0.0%** | **0.0%** | 697.7 ms | 1209.7 ms | **0.423x** |
| English Quiet (`precision`) | `mlx small` | 11.76% | 23.53% | 9.20% | **0.0%** | **0.0%** | 731.1 ms | 1029.8 ms | **0.359x** |
| English Quiet (`fast`) | `mlx large-v3-turbo-q4` | 23.53% | 29.41% | 11.49% | **0.0%** | **0.0%** | 2205.4 ms | 2400.2 ms | 1.737x |
| English Quiet (`balanced`) | `mlx large-v3-turbo-q4` | **5.88%** | **11.76%** | **3.45%** | **0.0%** | **0.0%** | 2275.6 ms | 3508.8 ms | 1.214x |
| English Quiet (`precision`) | `mlx large-v3-turbo-q4` | 11.76% | 23.53% | 9.20% | **0.0%** | **0.0%** | 3514.1 ms | 4706.2 ms | 1.627x |
| Telugu–English (`balanced`, constrained) | `mlx large-v3-turbo-q4` | — | — | 57.58% (streamed) | **0.0%** | **0.0%** | 17725.8 ms | 17778.5 ms | 8.718x |

### Empirical Architecture Takeaways
- **Why `small` stays default for Live Streaming**: On M4 16 GB RAM, `mlx small` runs at **0.36x–0.42x RTF** (~450–730 ms median inference), whereas `mlx large-v3-turbo-q4` runs at **1.21x–1.74x RTF** (exceeding real time during live chunked streaming) and **8.7x RTF** on long Telugu-English chunks—making `small` essential for smooth real-time English live captions while `large-v3-turbo-q4` excels on explicit Precision / Telugu-English uploads.
- **Language Hallucination Elimination**: Constrained language selection + unexpected-script guards eliminated out-of-domain script drift (`wrong_language_rate = 0.0%`, `unexpected_script_rate = 0.0%` across every test run).
- **Multilingual RAG Quality**: `intfloat/multilingual-e5-small` + FAISS (evaluated via `GET /api/rag/evaluate`) retrieved target segments across Telugu–English bilingual queries with prompt-injection delimiters active.

> Note: Automated benchmarks above use `[SYNTHETIC]` TTS fixtures under `datasets/synthetic/`. See [Real-World Consented Evaluation Protocol](docs/REAL_WORLD_EVALUATION_PROTOCOL.md) and [Manual Microphone Testing Checklist](docs/MANUAL_MIC_TESTING.md) for physical hardware tests.

---

## Verified Application Screenshots

### Settings & Accessibility Controls (V2 Defaults + Reduced Motion / Large Text)
![Speakify V2 Settings and Accessibility](docs/screenshots/v2_settings_accessibility.png)

### AI Performance & Benchmarking Lab
![Speakify AI Benchmarking Lab](docs/screenshots/benchmarking_lab.png)

---

## Quick Start (macOS / Linux)

### 1. Clone & Bootstrap Environment
```bash
git clone https://github.com/Vishwatej384/Speakify-.git
cd Speakify-
./scripts/setup_macos.sh
```

### 2. Apply Migrations & Pre-Download Open-Source Models
```bash
cd backend && .venv/bin/alembic upgrade head && cd ..
backend/.venv/bin/python scripts/download_models.py --asr-model small --embeddings
```

### 3. Start Local Servers
```bash
./scripts/run_dev.sh
```
- Frontend UI: `http://localhost:5173`
- Backend API & Readiness: `http://127.0.0.1:8000/api/ready`

### 4. Docker Compose Deployment
```bash
docker compose up --build
```

---

## Documentation Index

- [V2 Upgrade Roadmap](docs/V2_ROADMAP.md)
- [Feature Status Matrix](docs/FEATURE_STATUS.md)
- [Changelog](CHANGELOG.md)
- [Contributing Guide](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)
- [System Design](docs/SYSTEM_DESIGN.md)
- [Adaptive Inference Methodology](docs/ADAPTIVE_INFERENCE.md)
- [WebSocket Protocol](docs/WEBSOCKET_PROTOCOL.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Evaluation Methodology](docs/EVALUATION_METHODOLOGY.md)
- [Real-World Consented Evaluation Protocol](docs/REAL_WORLD_EVALUATION_PROTOCOL.md)
- [Manual Microphone Testing Checklist](docs/MANUAL_MIC_TESTING.md)
- [Troubleshooting & Deployment](docs/DEPLOYMENT.md)

---

## Security & Known Limitations

- **SQLite Encryption**: User passwords are salted & hashed with `bcrypt`. Local SQLite files (`data/speakify.db`) are stored unencrypted on disk unless OS full-disk encryption (e.g., macOS FileVault or Linux LUKS) is enabled.
- **Physical Microphone Testing**: Automated WebSocket/audio tests use synthetic PCM16/WAV streams; live acoustic room testing requires manual user participation via [Manual Microphone Testing](docs/MANUAL_MIC_TESTING.md).
- **Competing Simultaneous Voices**: Spectral `noisereduce` improves stationary fan/AC noise but cannot cleanly unmix two equal-volume simultaneous speakers; overlapping turns are flagged explicitly rather than guessed.
- **License**: Original code licensed under the [MIT License](LICENSE). Third-party models and libraries retain their respective open-source licenses.
