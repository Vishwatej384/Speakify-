# Adaptive Speech Inference Methodology

## Research Question
> *Can adaptive audio segmentation and selective reprocessing improve the latency-accuracy trade-off for Telugu-English code-switched speech recognition in noisy environments on consumer hardware?*

## Control Loop (`backend/app/speech/adaptive_engine.py`)

At every incoming audio chunk, the engine evaluates:
1. **Acoustic Signal Quality (`snr_db`)** via Silero VAD speech/non-speech separation and adaptive noise floor tracking.
2. **Backpressure (`queue_depth`)** from `BoundedAudioQueue`.
3. **Host Load (`cpu_percent`, `ram_percent`)** via `psutil`.
4. **Recent Model Uncertainty (`last_confidence`)** calibrated from Whisper segment `avg_logprob`, `no_speech_prob`, and SNR.

### Modes Implemented
- **`fixed` (Baseline)**: Fixed `2.0s` chunking with `beam_size=1`, no VAD-endpoint early flush, and no selective reprocessing.
- **`fast`**: `1.1s` sliding target window, early partial emissions (`~0.85s`), `beam_size=1`.
- **`accuracy`**: `3.5s` VAD-endpointed windows with `beam_size=4` and selective reprocessing.
- **`adaptive` (Speakify Engine)**:
  - Shrinks window (`1.4s`, `beam=1`) when `queue_depth >= 12` or `cpu > 82%` to bound latency.
  - Expands window (`3.0s–3.2s`, `beam=3`) when `snr_db < 8 dB` or `last_confidence < 0.62`.
  - Flushes early when speech pauses (`silence_sec >= 0.55s`) so natural turn boundaries finalize quickly.
  - Triggers **Selective Reprocessing** using `1.0s` prior audio context and higher beam size when `confidence < 0.62` or critical entities (dates, numbers, deadlines) are uncertain, accepting the refined hypothesis only if calibrated confidence improves by `> 0.04`.
  - Applies **Transcript Stabilization** (`TranscriptStabilizer`) via longest-common-prefix/suffix overlap trimming and `rapidfuzz` tail matching so finalized text never flickers or duplicates across window boundaries.
