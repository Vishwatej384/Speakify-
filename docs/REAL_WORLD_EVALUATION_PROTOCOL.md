# Real-World Consented Evaluation Protocol

This protocol governs real human speech evaluation in Speakify so accuracy claims are grounded in verified human data rather than synthetic TTS fixtures.

## 1. Consent & Ethical Rules
- Every participant MUST provide explicit informed consent before any audio is saved to `datasets/consented/`.
- Store only 16 kHz mono WAV files (`consent_verified: true`) and never commit private recordings to Git (`datasets/consented/*.wav` is gitignored unless explicitly shared).

## 2. Recording Scenarios (Minimum 5 Conditions)
1. **Quiet Room (Baseline)**: Single speaker, 16–22 dB+ SNR, English-only and Telugu-only prompts.
2. **Telugu–English Code-Switched Speech**: Natural intra-sentence mixing (e.g., classroom explanations, technical standups mixing English terms with Telugu grammar/script).
3. **Ceiling Fan / AC Noise**: Stationary low-frequency fan/AC background (6–12 dB SNR), evaluated with **Noise Suppression OFF vs ON**.
4. **Background Chatter / Cafeteria**: Non-stationary competing speech (evaluated conservatively; document residual errors honestly).
5. **Multi-Speaker + Overlapping Turns**: 2–4 speakers taking turns plus deliberate 1–2s simultaneous overlap intervals.

## 3. Ground-Truth Annotation Format
Add entries to `datasets/consented/manifest.json` matching `datasets/consented/manifest.example.json`:
- `reference_transcript`: verbatim human transcription preserving Telugu (`తెలుగు`), Hindi (`हिन्दी`), Tamil (`தமிழ்`), and English words without translating.
- `speaker_turns`: list of `[start_sec, end_sec, "Speaker 1"]` timestamps for DER calculation.

## 4. Metrics & Evaluation Command
Evaluate across `fixed`, `fast`, `accuracy`, and `adaptive` modes using `app.analytics.benchmark.run_pipeline_benchmark`:
- **Normalized WER & Raw WER** (`jiwer`), **CER**
- **Critical-Info Accuracy** (dates, times, deadlines, phone numbers, names)
- **DER** (Diarization Error Rate over 100ms grid)
- **Median & P95 ASR Inference Latency** vs **Median & P95 E2E Caption Latency**
- **Real-Time Factor (RTF)** and **CPU / RSS Memory**
