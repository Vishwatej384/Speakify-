# Evaluation Methodology

## Integrity Rules
1. **No Fabricated Accuracy**: Word Error Rate (WER) and Character Error Rate (CER) are computed strictly via `jiwer` against verified reference transcripts — never inferred from Whisper log probabilities.
2. **Synthetic vs. Consented Separation**: Automated CI and built-in ablation experiments run on clearly labeled `[SYNTHETIC]` fixtures unless a consented recording manifest (`datasets/consented/manifest.json`) is supplied.
3. **Code-Switching Preservation**: Accuracy evaluation checks whether Telugu script (`\u0C00-\u0C7F`) and English words are preserved simultaneously without silent translation.

## Metrics Computed (`backend/app/analytics/benchmark.py`)
- **WER / CER**: Normalized lowercase word/character error rates via `jiwer`.
- **Critical Information Accuracy**: Recall of dates, times, deadlines, phone numbers, numbers, and proper nouns against reference transcripts.
- **DER (Diarization Error Rate)**: Evaluated over 100ms time steps when reference speaker turn annotations are available.
- **Median & P95 Latency (ms)**: Wall-clock chunk-to-caption emission time.
- **Real-Time Factor (RTF)**: Total processing wall time divided by audio duration (`< 1.0` indicates faster-than-real-time execution).
- **CPU (%) & Peak RSS Memory (MB)**: Measured via `psutil`.

## Reproducing CLI Benchmarks
```bash
backend/.venv/bin/python scripts/run_benchmarks.py
```
Outputs are written to `benchmarks/results/latest_benchmark.json` and `latest_benchmark.csv`.
