# Speakify — Architecture & Implementation Plan

## 1. Hardware & Environment Profile (Verified)
- **Host OS**: macOS 27.0.1 (`arm64`)
- **CPU/SoC**: Apple M4
- **Unified Memory**: 16 GB RAM
- **Python**: 3.13.15
- **Node.js / npm**: v25.6.1 / 11.9.0
- **Ollama**: `/usr/local/bin/ollama` detected
- **Docker**: `/usr/local/bin/docker` detected

### Key Technical Decisions
1. **Hardware-Aware ASR Routing**:
   - On Apple Silicon (M4, 16 GB), `mlx-whisper` (Metal GPU acceleration) provides fast local inference, while `faster-whisper` (CTranslate2 INT8/FP16) serves as the portable cross-platform CPU/GPU fallback (including Docker/Linux and x86 Macs).
   - Default model recommendation on M4 16 GB: `small` (multilingual) for low-latency live streaming (`mlx-community/whisper-small-mlx` or `faster-whisper` `small`), with configurable `tiny`, `base`, `small`, `medium`, and `large-v3-turbo`.
2. **Code-Switched Multilingual Strategy (Telugu-English Priority)**:
   - Whisper multilingual models preserve native scripts (Telugu `తెలుగు`, Hindi `हिन्दी`, Tamil `தமிழ்`, English) when `task="transcribe"` is enforced (never `"translate"`).
   - Auto language detection per utterance with manual override (`auto`, `en`, `te`, `hi`, `ta`) and custom vocabulary initial_prompt biasing.
   - Code-switching detector computes script ratios (Latin vs Telugu/Devanagari/Tamil Unicode blocks), flags mixed-script segments, and computes language confidence warnings when acoustic probability or script coherence is low.
3. **Audio Preprocessing & Bounded Backpressure**:
   - Browser Web Audio API (`AudioWorklet` / PCM16 16 kHz mono downsampler) streams frames over WebSocket to FastAPI.
   - Bounded `asyncio.Queue(maxsize=64)` drops/coalesces stale frames when overloaded, tracking queue depth & drop metrics instead of allowing unbounded memory growth.
   - Preprocessing pipeline: DC offset removal -> RMS/peak normalization -> Silero VAD (`silero-vad` ONNX/Torch) with energy fallback -> Spectral/stationary noise suppression (`noisereduce` / Wiener spectral gating) -> SNR & clipping estimation -> Overlapping speech heuristic detection (spectral flux + energy modulation + dual-speaker spectral variance).
4. **Adaptive Speech Inference Engine (Primary Research Contribution)**:
   - Monitors live SNR, noise floor, queue depth, CPU/RAM load, speech duration, and token log-prob uncertainty.
   - **Fast Mode**: 0.8s–1.2s incremental sliding context for rapid preliminary partials.
   - **Accuracy Mode**: 2.5s–4.5s VAD-aligned segments with beam search + context carryover.
   - **Adaptive Mode**: Dynamically adjusts segment window (0.8s to 5.0s) based on speech pause boundaries, SNR, and queue pressure; triggers selective reprocessing when mean token probability < threshold or critical entities (numbers/dates/names) have low confidence; stabilizes captions via Longest-Common-Prefix hypothesis locking to avoid flickering finalized text.
5. **Speaker Diarization & Overlapping Speech**:
   - Online speaker turn clustering using acoustic MFCC + pitch/formant + spectral centroid embeddings with cosine similarity and adaptive threshold (plus optional `pyannote.audio` pipeline if `SPEAKIFY_HF_TOKEN` is configured).
   - Never fabricates real person names: emits `Speaker 1..N` and `Speaker unclear`, with manual rename UI and persistent speaker maps.
6. **Authentication & Privacy-First Local Storage**:
   - Full local account system: Sign Up / Create Account, Sign In, JWT bearer auth, PBKDF2-HMAC/bcrypt password hashing, per-user isolated SQLite/SQLAlchemy records (PostgreSQL-ready via `asyncpg`/`psycopg`), explicit microphone consent gate, recording OFF by default, and configurable retention/delete/export-before-delete.
7. **Conversation Intelligence (Non-Blocking Secondary Pipeline)**:
   - Runs asynchronously on finalized segments: entity/critical-info extractor (dates, times, deadlines, phone numbers, numbers, names), action-item extractor, structured meeting summary generator (extractive + optional local Ollama LLM), `sentence-transformers` (`all-MiniLM-L6-v2`) + `FAISS` vector index for timestamp-cited RAG chat, and personalized vocabulary manager.
8. **Multi-Device Live Rooms & WCAG 2.2 AA Accessibility**:
   - WebSocket room manager with room code, join URL, SVG QR code, host/participant/read-only roles, independent per-viewer translation target, auto-reconnect, and session expiration.
   - Dedicated full-screen Accessibility Mode with adjustable font size, high-contrast theme, pause-scroll with "Return to Live" indicator, and full keyboard navigation.
9. **Benchmarking & Reproducible Evaluation**:
   - Genuine metrics computed against ground-truth reference transcripts using `jiwer` (WER, CER), critical-information accuracy, diarization error rate (where reference annotations exist), RTF, median/P95 latency, queue depth, and CPU/RAM usage.
   - Synthetic audio fixtures clearly labeled `[SYNTHETIC]` for deterministic offline CI tests alongside consented dataset scaffolding (`datasets/`).

## 2. Execution Phases
- **Phase 1**: Repo setup, environment/dependencies, Auth + DB, Web Audio capture, WebSocket streaming, Noise/VAD pipeline, Multilingual ASR + Stabilization, Persistence + Export, Baseline Benchmarking.
- **Phase 2**: Speaker diarization, Live translation, Confidence-aware critical highlighting + inline edit, Meeting summaries, Action items, Search + Audio jump, RAG Chat, Custom vocabulary, Audio file upload transcription.
- **Phase 3**: Full Adaptive Inference Engine + ablation experiments, Overlapping speech detection, Multi-device rooms + QR, WCAG 2.2 AA Accessibility mode, Analytics Dashboard, Security hardening, Docker/macOS scripts, Full test suite + browser verification + complete documentation.
