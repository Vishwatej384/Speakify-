# Speakify Feature Status Matrix

Status Legend: `Planned` | `In progress` | `Implemented` | `Tested` | `Blocked`

| ID | Feature / Capability | Phase | Status | Independent Verification Notes |
|---|---|---|---|---|
| F0 | Authentication (Signup / Login / Profile / Isolation) | 1 | Tested | Pytest (JWT, bcrypt, rate-limit, prod secret check, user isolation) + Browser QA |
| F1 | Real-Time Speech-to-Text & Bounded Queue | 1 | Tested | Bounded queue backpressure & WS PCM16 streaming tested in Pytest; **manual physical mic test required** |
| F2 | Multilingual Code-Switched Recognition (Te-En) | 1 | Tested | `mlx large-v3-turbo` achieved 10% WER / 9.09% CER preserving Telugu script on `[SYNTHETIC]` TTS; `small` transliterates Telugu |
| F3 | Intelligent Background Noise Suppression & VAD | 1 | Tested | Silero VAD (ONNX) + `noisereduce` + clipping/SNR tests + 6 dB SNR ablation verified |
| F4 | Speaker Diarization (Online + Manual Rename) | 2 | Tested | Pitch+MFCC clustering achieved `0.0` DER on multi-speaker fixture; inline rename verified in Browser QA |
| F5 | Overlapping Speech Detection | 3 | Tested | Autocorrelation periodicity + flatness detector verified on single vs simultaneous speakers |
| F6 | Live Translation (Stacked & Side-by-Side) | 2 | Tested | Async pipeline + honest local model unavailability reporting tested; requires NLLB/Ollama download for live translation |
| F7 | Confidence-Aware Captions & Entity Highlighting | 2 | Tested | SNR-calibrated confidence + entity spans + inline edit verified in Pytest & Browser QA |
| F8 | Adaptive Speech Inference Engine | 3 | Tested | Pause-aligned segmentation + selective reprocessing reduced noisy 6 dB WER from 37.5% (fixed) to 25.0% (adaptive) |
| F9 | Automatic Meeting Summaries | 2 | Tested | Extractive + optional Ollama summary with timestamp citations verified |
| F10 | Automatic Action Item Extraction | 2 | Tested | Extraction + `Unspecified` fallback + false-name filtering + CSV/JSON export verified |
| F11 | Chat With Your Conversations (Local RAG) | 2 | Tested | `intfloat/multilingual-e5-small` + FAISS achieved 4/4 on English & Telugu queries; off-topic guardrail verified |
| F12 | Intelligent Transcript Search & Audio Jump | 2 | Tested | Keyword, semantic, hybrid, speaker, language filters verified in Pytest & Browser QA |
| F13 | Personalized Vocabulary Engine | 2 | Tested | CRUD + Whisper initial_prompt injection verified |
| F14 | Multi-Device Live Rooms (Code / URL / QR) | 3 | Tested | Room creation, QR SVG, WS host role enforcement & broadcast verified |
| F15 | Accessibility Mode (WCAG 2.2 AA) | 3 | Tested | Fullscreen stage toggle, font scaling, high contrast & pause-scroll verified in Browser QA |
| F16 | Offline Privacy Mode & Consent Controls | 1 | Tested | Explicit mic consent, recording OFF default, retention purge, archive export & delete-all verified |
| F17 | Session Management & Exports (TXT/CSV/JSON/PDF/SRT/VTT) | 1 | Tested | Full CRUD + all 6 export formats verified in Pytest |
| F18 | Audio File Transcription Upload | 2 | Tested | Upload validation, owner-only job polling & async worker verified in Pytest |
| F19 | AI Performance & Benchmarking Dashboard | 3 | Tested | Separate ASR Inference vs E2E Caption latency, `jiwer` WER/CER, DER, RTF & charts verified in Browser QA |
