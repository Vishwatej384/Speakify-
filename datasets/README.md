# Speakify Evaluation Dataset Structure

This directory separates **consented real-world recordings** from **synthetic test fixtures**.

## 1. Consented Recordings (`datasets/consented/`)
Store only audio recordings for which all speakers have provided explicit written/verbal consent.
Each recording must have an entry in `datasets/consented/manifest.json` following `manifest.example.json`:
- `audio_file`: relative path to 16 kHz mono WAV
- `environment`: `quiet_room` | `noisy_classroom` | `office` | `street`
- `languages`: e.g., `["te", "en"]`
- `code_switched`: `true` | `false`
- `reference_transcript`: manually verified ground-truth transcript (preserving Telugu/Hindi/Tamil scripts)
- `speaker_turns`: list of `[start_sec, end_sec, "Speaker 1"]` for DER evaluation
- `consent_verified`: `true`

## 2. Synthetic Test Fixtures (`datasets/synthetic/`)
Used solely for deterministic CI checks and baseline pipeline validation.
Every synthetic fixture and any metric derived from it MUST remain labeled `[SYNTHETIC]` and must never be reported as real-world human speech accuracy.
