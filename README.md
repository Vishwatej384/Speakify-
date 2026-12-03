# Speakify

**Every Voice. Every Language. Understood.**

Speakify is a privacy-focused, local-first, real-time multilingual AI speech intelligence and accessibility platform built for Indian college classrooms, corporate meetings, group discussions, multilingual conferences, and deaf/hard-of-hearing accessibility.

> Speakify runs local speech recognition, Voice Activity Detection, spectral noise suppression, speaker diarization, semantic FAISS RAG, and adaptive inference orchestration on your own hardware without requiring paid cloud APIs.

---

## Key Capabilities

- **Local Authentication & Per-User Isolation**: Sign Up / Create Account, Sign In, profile preferences, password updates, and strict per-user SQLite/SQLAlchemy isolation (`PostgreSQL`-ready).
- **Real-Time Speech-to-Text (`WS /ws/transcribe`)**: Continuous browser Web Audio API (`PCM16 16 kHz`) streaming over WebSockets into a bounded async queue (`maxsize=64`) with backpressure, partial vs. stabilized final captions, and timestamps.
- **Multilingual & Telugu–English Code-Switched Recognition**: Enforces `task="transcribe"` (never silent translation), preserves Telugu (`తెలుగు`), Hindi (`हिन्दी`), Tamil (`தமிழ்`), and English scripts, detects intra-sentence code-switching, and flags language uncertainty.
- **Intelligent Background Noise Suppression & VAD**: Configurable pipeline combining Butterworth high-pass rumble removal, Silero VAD (ONNX), stationary/non-stationary `noisereduce` spectral gating, SNR monitoring, and clipping detection.
- **Adaptive Speech Inference Engine (Primary Research Contribution)**: Dynamically adjusts segmentation windows (`1.1s–3.5s`), beam search width, and selective low-confidence segment reprocessing based on live SNR, queue depth, CPU/RAM load, and calibrated confidence.
- **Speaker Diarization & Overlapping Speech Detection**: Online acoustic embedding clustering (`Speaker 1..N` / `Speaker unclear`) with manual participant renaming, color badges, and dual-speaker overlap warnings (`"Overlapping speech detected — please confirm this statement."`).
- **Confidence-Aware Captions & Inline Editing**: Highlights names, phone numbers, dates, times, deadlines, numerical values, and low-confidence words with one-click edit & confirm.
- **Live Translation (Stacked & Side-by-Side)**: Asynchronous non-blocking translation via cached local NLLB-200 or local Ollama runtime, with honest uncertainty/unavailability reporting.
- **Conversation AI & Intelligent Search**: Structured meeting summaries, grounded action-item extraction (`Unspecified` when missing), local `SentenceTransformer` + `FAISS` RAG chat with timestamp citations, and hybrid/semantic/keyword search.
- **Multi-Device Live Rooms**: Host live caption rooms via 6-character code, shareable URL, and QR code with host/participant/read-only roles and independent per-viewer translation preferences.
- **WCAG 2.2 AA Accessibility Mode**: Full-screen caption stage, live font scaling, high-contrast/dark/light themes, pause-scroll with "Return to Live Captions", and keyboard shortcuts.
- **Session Management & 6-Format Exports**: Rename, search, delete, audio jump (when consented recording is enabled), and export to `TXT`, `CSV`, `JSON`, `PDF`, `SRT`, and `VTT`.
- **AI Performance & Benchmarking Lab**: Real `jiwer` WER/CER, Critical-Info Accuracy, DER, Median/P95 latency, RTF, CPU/RAM telemetry, and reproducible ablation runners.

---

## System Architecture

```mermaid
flowchart TD
    A[Browser Microphone - Web Audio API] -->|PCM16 16kHz Mono| B[FastAPI WebSocket Gateway]
    B --> C[BoundedAudioQueue max=64]
    C --> D[High-Pass + NoiseReduce + Silero VAD]
    D --> E[Adaptive Inference Engine]
    E -->|Apple Silicon MLX or Faster-Whisper| F[Multilingual ASR]
    F --> G[Transcript Stabilizer & Deduplicator]
    G --> H[Online Acoustic Speaker Diarizer]
    H --> I[Entity & Calibrated Confidence Analyzer]
    I --> J[(SQLite / PostgreSQL)]
    I --> K[Live Room Broadcaster + QR]
    I -->|Async Non-Blocking| L[Local NLLB / Ollama Translator]
    J --> M[FAISS + SentenceTransformer RAG / Summaries / Actions]
```

---

## Technology Stack

- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, Lucide Icons, Recharts, Web Audio API, `qrcode.react`
- **Backend**: Python 3.13, FastAPI, Uvicorn, WebSockets, AsyncIO, Pydantic v2, SQLAlchemy 2 (Async SQLite / PostgreSQL-ready)
- **AI / ML**: `faster-whisper` (CTranslate2), `mlx-whisper` (Apple Silicon Metal), `silero-vad` (ONNX), `noisereduce`, `sentence-transformers`, `faiss-cpu`, `scikit-learn`, `jiwer`, optional Ollama / NLLB-200
- **Testing & DevOps**: Pytest, Ruff, Vitest, React Testing Library, ESLint, Docker, Docker Compose, GitHub Actions

---

## Quick Start (macOS / Linux)

### 1. Automated Setup
```bash
git clone <your-repo-url> Speakify
cd Speakify
./scripts/setup_macos.sh
```

### 2. Pre-download Local Models
```bash
backend/.venv/bin/python scripts/download_models.py --asr-model small --embeddings
```
Optional local translation weights (~2.4 GB):
```bash
backend/.venv/bin/python scripts/download_models.py --translation
```

### 3. Run Development Servers
```bash
./scripts/run_dev.sh
```
- Frontend UI: `http://localhost:5173`
- Backend API & Docs: `http://127.0.0.1:8000/docs`

### Docker Execution
```bash
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend: `http://127.0.0.1:8000`

---

## Documentation Index

- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [Feature Status Matrix](docs/FEATURE_STATUS.md)
- [System Design](docs/SYSTEM_DESIGN.md)
- [Adaptive Inference Methodology](docs/ADAPTIVE_INFERENCE.md)
- [WebSocket Protocol](docs/WEBSOCKET_PROTOCOL.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [Evaluation Methodology](docs/EVALUATION_METHODOLOGY.md)
- [Deployment & Troubleshooting](docs/DEPLOYMENT.md)

---

## Measured Baseline Benchmarks (`[SYNTHETIC]` TTS Fixture)

Executed on **Apple M4 (16 GB RAM)** using `faster-whisper` (`tiny`, `int8`, CPU) against `datasets/synthetic/en_demo_fixture.wav` (`scripts/run_benchmarks.py`):

| Experiment | WER | CER | Critical Info Acc | Median Latency | P95 Latency | RTF |
|---|---:|---:|---:|---:|---:|---:|
| `fixed_clean` (2.0s fixed window) | 43.75% | 16.09% | 75.0% | 469.6 ms | 1277.5 ms | 0.233x |
| `adaptive_clean` (Adaptive Engine) | 43.75% | 24.14% | 75.0% | 534.0 ms | **817.5 ms** | 0.291x |
| `noisy_raw_ns_off` (6 dB SNR, Raw) | 68.75% | 41.38% | 50.0% | 1674.1 ms | 2703.5 ms | 0.594x |
| `noisy_ns_on` (6 dB SNR, Spectral NS) | **56.25%** | **24.14%** | **75.0%** | **554.9 ms** | **1921.7 ms** | 0.607x |
| `vocab_enabled` (6 dB SNR + Vocab Prompt) | **37.50%** | **21.84%** | 50.0% | 521.6 ms | 1925.1 ms | 0.881x |

> Note: These numbers are measured on a `[SYNTHETIC]` macOS TTS fixture with `tiny` CPU weights to verify the pipeline end-to-end. Real-world human speech accuracy with `small` / `mlx-whisper` should be evaluated using consented recordings in `datasets/consented/`.

---

## Privacy Policy & Consent

1. **Local-First Execution**: Speech recognition, VAD, noise suppression, diarization, search, and transcript storage run locally by default.
2. **Explicit Consent**: Live microphone capture requires explicit user confirmation. Audio recording to disk is **disabled by default** and only enabled when opted in per session.
3. **Data Ownership & Deletion**: Users can export sessions (`TXT/CSV/JSON/PDF/SRT/VTT`), configure retention days, delete individual sessions, or wipe all local session data from Settings.
4. **No Silent Telemetry**: Speakify never uploads audio or transcripts to third-party services.

---

## Known Limitations

- **Competing Voices / Heavy Babble**: Spectral noise suppression (`noisereduce`) attenuates stationary noise (fans, AC) effectively but cannot cleanly separate simultaneous competing voices; overlapping speech is flagged for manual confirmation rather than fabricated.
- **Speaker Diarization Without Pyannote**: Default offline acoustic MFCC/spectral clustering distinguishes distinct voices without requiring gated HuggingFace tokens, though accuracy on very similar voices or rapid cross-talk is lower than full offline Pyannote pipelines.
- **Telugu–English Intra-Sentence Mixing**: Whisper `small` preserves Telugu script well on clear speech, though fast intra-word code-switching can still produce transliterations in noisy rooms; personalized vocabulary prompting and inline confirmation mitigate this.
- **Browser Mic over Plain HTTP on LAN**: Modern browsers only allow `getUserMedia` on `localhost` or `HTTPS`. Host devices use `localhost`; remote room viewers on LAN devices operate in read-only/participant viewing mode unless HTTPS is configured.

---

## License

Original application code is licensed under the [MIT License](LICENSE). Third-party models and libraries retain their respective open-source licenses (`faster-whisper` MIT, `mlx-whisper` MIT, `silero-vad` MIT, `sentence-transformers` Apache 2.0, `faiss` MIT).
