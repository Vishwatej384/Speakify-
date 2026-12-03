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
- [Real-World Consented Evaluation Protocol](docs/REAL_WORLD_EVALUATION_PROTOCOL.md)
- [Manual Microphone Testing Checklist](docs/MANUAL_MIC_TESTING.md)
- [Deployment & Troubleshooting](docs/DEPLOYMENT.md)

---

## Measured Apple M4 Benchmarks (`[SYNTHETIC]` TTS Fixtures)

Executed natively on **Apple M4 (16 GB RAM)** with Metal GPU acceleration (`mlx-whisper`, warm weights) via `scripts/run_benchmarks.py`:

| Experiment | Model | WER | Raw WER | CER | DER | ASR Inf (Med) | E2E Cap (Med) | RTF |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| English Quiet (`fixed`) | `mlx small` | 6.25% | 18.75% | 3.57% | — | 470.7 ms | 515.3 ms | 0.387x |
| English Quiet (`adaptive`) | `mlx small` | **0.00%** | 12.50% | **0.00%** | — | 687.1 ms | 1204.8 ms | **0.418x** |
| Multi-Speaker (`adaptive`) | `mlx small` | 4.55% | 13.64% | 2.92% | **0.00%** | 486.5 ms | 1032.4 ms | **0.325x** |
| Noisy 6 dB (`fixed`, NS on) | `mlx small` | 37.50% | — | 25.00% | — | 469.8 ms | 507.1 ms | 0.475x |
| Noisy 6 dB (`adaptive`, NS on) | `mlx small` | **25.00%** | — | **19.10%** | — | 1500.0 ms | 2058.9 ms | **0.608x** |
| Telugu–English (`adaptive`) | `mlx small` | 60.00% | 70.00% | 74.24% | — | 2522.3 ms | 3208.0 ms | 1.018x |
| Telugu–English (`adaptive`) | `mlx large-v3-turbo` | **10.00%** | **20.00%** | **9.09%** | — | 5363.1 ms | 7037.1 ms | 2.230x |

### Key Empirical Takeaways
- **Real-Time Live Captions**: `mlx small` runs at **0.32x–0.61x RTF** (faster than real time) with **0.0% WER** on clean English and **0.0% DER** on multi-speaker turns.
- **Telugu–English Native Script Preservation**: `tiny`/`base`/`small` often transliterate Telugu into Roman script (`Guruvaram`), whereas `large-v3-turbo` preserves Telugu Unicode script (`వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను`) at **10.0% WER / 9.09% CER** (best suited for Accuracy Mode or asynchronous audio uploads on 16 GB RAM).
- **Multilingual RAG Embeddings**: `intfloat/multilingual-e5-small` achieved **4/4 Recall@1** on cross-lingual English ↔ Telugu retrieval, outperforming `paraphrase-multilingual-MiniLM-L12-v2` (2/4, lacks Telugu coverage) and `all-MiniLM-L6-v2` (missed English→Telugu semantic match).

> Note: Automated benchmarks above use `[SYNTHETIC]` macOS TTS (`Rishi`, `Tara`, `Geeta`) fixtures. See [Real-World Evaluation Protocol](docs/REAL_WORLD_EVALUATION_PROTOCOL.md) and [Manual Mic Testing](docs/MANUAL_MIC_TESTING.md) for human evaluation procedures.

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
