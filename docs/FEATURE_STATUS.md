# Speakify Feature Status Matrix

Status Legend: `Planned` | `In progress` | `Implemented` | `Tested` | `Blocked`

| ID | Feature / Capability | Phase | Status | Verification Notes |
|---|---|---|---|---|
| F0 | Authentication (Signup / Login / Profile / Isolation) | 1 | Tested | Pytest + Vitest + live browser verified |
| F1 | Real-Time Speech-to-Text & Bounded Queue | 1 | Tested | Bounded queue + WebSocket streaming tested; live mic requires browser hardware interaction |
| F2 | Multilingual Code-Switched Recognition (Te-En) | 1 | Tested | Script analysis, code-switch & mismatch tests pass; Whisper `task="transcribe"` enforced |
| F3 | Intelligent Background Noise Suppression & VAD | 1 | Tested | Silero VAD (ONNX) + `noisereduce` + clipping/SNR tests + synthetic ablation pass |
| F4 | Speaker Diarization (Online + Manual Rename) | 2 | Tested | Acoustic MFCC clustering + speaker rename API tested |
| F5 | Overlapping Speech Detection | 3 | Tested | Spectral variance detector + `Speaker unclear` fallback tested |
| F6 | Live Translation (Stacked & Side-by-Side) | 2 | Tested | Async pipeline + honest local unavailability/uncertainty handling tested |
| F7 | Confidence-Aware Captions & Entity Highlighting | 2 | Tested | SNR-calibrated confidence + entity spans + inline edit tested |
| F8 | Adaptive Speech Inference Engine | 3 | Tested | `fixed` / `fast` / `accuracy` / `adaptive` + selective reprocessing benchmarked |
| F9 | Automatic Meeting Summaries | 2 | Tested | Extractive + optional Ollama summary with timestamp citations tested |
| F10 | Automatic Action Item Extraction | 2 | Tested | Extraction + `Unspecified` preservation + CSV/JSON export tested |
| F11 | Chat With Your Conversations (Local RAG) | 2 | Tested | FAISS + SentenceTransformer/TF-IDF retrieval + guardrail tested |
| F12 | Intelligent Transcript Search & Audio Jump | 2 | Tested | Keyword, semantic, hybrid, speaker, language filters tested |
| F13 | Personalized Vocabulary Engine | 2 | Tested | CRUD + Whisper initial_prompt injection + ablation benchmarked |
| F14 | Multi-Device Live Rooms (Code / URL / QR) | 3 | Tested | Room creation, QR SVG, WS broadcast & independent viewer translation tested |
| F15 | Accessibility Mode (WCAG 2.2 AA) | 3 | Implemented | Fullscreen stage, font scale, high contrast, pause-scroll, keyboard shortcuts |
| F16 | Offline Privacy Mode & Consent Controls | 1 | Tested | Explicit mic consent, recording OFF by default, retention & delete-all tested |
| F17 | Session Management & Exports (TXT/CSV/JSON/PDF/SRT/VTT) | 1 | Tested | Full CRUD + all 6 export formats verified in Pytest |
| F18 | Audio File Transcription Upload | 2 | Tested | Upload validation + async background worker implemented |
| F19 | AI Performance & Benchmarking Dashboard | 3 | Tested | `jiwer` WER/CER, Critical-Info Accuracy, DER, P95, RTF, CPU/RAM tested |
