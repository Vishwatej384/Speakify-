# WebSocket Protocol Specification

## 1. Live Microphone Stream: `WS /ws/transcribe/{session_id}?token=<jwt>`

### Client → Server
- **Binary Frames**: Raw little-endian `PCM16` (`int16`) mono audio sampled at `16000 Hz`.
- **JSON Control Frames**:
  - `{"type": "pause"}` — Pauses ingestion and flushes current speech buffer.
  - `{"type": "resume"}` — Resumes audio ingestion.
  - `{"type": "config", "mode": "adaptive|fast|accuracy|fixed", "language": "auto|en|te|hi|ta", "noise_suppression": true, "translation_target": "te|null", "diarization_enabled": true}`
  - `{"type": "stop"}` — Cleanly closes queue, flushes tail, updates session duration & latency stats.

### Server → Client
- `{"type": "ready", "session_id": "...", "backend": "...", "model": "...", "silero_vad": true}`
- `{"type": "telemetry", "audio": {...}, "engine": {...}, "queue": {...}}`
- `{"type": "caption", "is_final": false, "text": "...", ...}` (Partial hypothesis)
- `{"type": "caption", "id": "...", "is_final": true, "text": "...", "speaker_label": "Speaker 1", "confidence": 0.89, "entities": [...], "overlapping_speech": false, ...}`
- `{"type": "translation_update", "segment_id": "...", "translated_text": "...", "translation_language": "te", "translation_uncertain": false, "translation_note": null}`
- `{"type": "error", "message": "..."}`

## 2. Multi-Device Live Room: `WS /ws/rooms/{room_code}?name=<name>&role=<host|participant|readonly>&translation=<lang>`

### Server → Client
- `{"type": "room_history", "room": {...}, "segments": [...]}`
- `{"type": "room_state", "room": {...}}`
- Broadcasted `caption` and `translation_update` frames from the host session.
- `{"type": "room_personal_translation", "segment_id": "...", "translated_text": "...", "target": "hi"}`

### Client → Server
- `{"type": "set_translation", "target": "te"}`
- `{"type": "translate_segment", "segment_id": "...", "text": "...", "source_lang": "en", "target": "te"}`
