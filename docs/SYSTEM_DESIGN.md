# Speakify System Design

## Architectural Overview

Speakify separates **real-time low-latency audio streaming** from **secondary conversation intelligence** so heavy NLP, vector indexing, or LLM summarization never blocks live caption emission.

```mermaid
flowchart LR
    Mic[Browser Mic / Web Audio API] -->|PCM16 16kHz Mono| WS[/ws/transcribe Gateway]
    WS --> Queue[BoundedAudioQueue max=64]
    Queue -->|Backpressure Drop Oldest| Pre[AudioPreprocessor]
    Pre -->|High-Pass + NoiseReduce + Silero VAD| Adaptive[AdaptiveInferenceEngine]
    Adaptive -->|MLX / Faster-Whisper| ASR[Multilingual ASR]
    ASR --> Stab[TranscriptStabilizer]
    Stab --> Diar[OnlineSpeakerDiarizer]
    Diar --> Entity[Critical Info & Uncertainty Analyzer]
    Entity --> Persist[(SQLite / PostgreSQL)]
    Entity --> Room[Live Room Broadcaster]
    Entity -->|Async Task| Trans[Local Translator]
    Persist --> Secondary[Secondary Pipeline: Summary, Actions, FAISS RAG]
```

## Key Subsystems

1. **Authentication & Tenant Isolation (`app/services/auth.py`)**:
   - Local JWT (`HS256`) + `bcrypt` salted password hashing.
   - All sessions, transcript segments, action items, vocabulary terms, and benchmark runs are scoped to `user_id`.
2. **Audio & Backpressure (`app/audio/`)**:
   - Bounded async queue (`maxsize=64`) drops oldest stale chunks under CPU pressure rather than accumulating unbounded latency.
   - Recording to `.wav` happens ONLY when `recording_consent=True` (OFF by default).
3. **Hardware-Aware ASR (`app/config.py`, `app/speech/transcriber.py`)**:
   - Auto-selects `mlx-whisper` when Apple Silicon Metal GPU is accessible, and `faster-whisper` (`int8` CPU or `float16` CUDA) otherwise.
   - Strictly enforces `task="transcribe"` so spoken Telugu, Hindi, Tamil, and English scripts are preserved rather than silently translated.
4. **Non-Blocking Secondary Pipeline (`app/intelligence/`)**:
   - Extracts action items with zero fabricated assignees/deadlines (`Unspecified` when absent).
   - Indexes finalized segments in FAISS (`all-MiniLM-L6-v2` with TF-IDF fallback) for grounded timestamp-cited RAG chat.
