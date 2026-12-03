#!/usr/bin/env python3
"""Reproducible CLI benchmark runner for Speakify's adaptive inference research experiments."""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.analytics.benchmark import run_pipeline_benchmark  # noqa: E402
from app.api.analytics_routes import _synthesize_test_speech_wav  # noqa: E402
from app.speech.transcriber import WhisperEngine  # noqa: E402


async def main() -> None:
    out_dir = ROOT / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    ref = "The demo is on Friday at 4 PM. Tejas, complete the backend API before Thursday evening."
    engine = WhisperEngine(backend="faster-whisper", model_size="tiny")

    experiments = [
        ("fixed_clean", "fixed", True, None, None),
        ("adaptive_clean", "adaptive", True, None, None),
        ("noisy_raw_ns_off", "adaptive", False, 6.0, None),
        ("noisy_ns_on", "adaptive", True, 6.0, None),
        ("vocab_enabled", "adaptive", True, 6.0, "Tejas, Speakify, backend API, Thursday"),
    ]

    results = []
    for name, mode, ns, snr, prompt in experiments:
        print(f"Running [SYNTHETIC] fixture experiment: {name}...")
        audio = _synthesize_test_speech_wav(ref, add_noise_snr_db=snr)
        res = await run_pipeline_benchmark(
            audio=audio,
            reference_text=ref,
            reference_language="en",
            mode=mode,
            noise_suppression=ns,
            vocabulary_prompt=prompt,
            whisper=engine,
        )
        results.append({"name": name, "synthetic": True, **res})

    json_path = out_dir / "latest_benchmark.json"
    json_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    csv_path = out_dir / "latest_benchmark.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "wer", "cer", "critical_info_accuracy", "median_latency_ms", "p95_latency_ms", "rtf", "hypothesis"])
        for r in results:
            m = r["metrics"]
            w.writerow([r["name"], m["wer"], m["cer"], m["critical_info_accuracy"], m["median_latency_ms"], m["p95_latency_ms"], m["rtf"], r["hypothesis"]])

    print(f"Saved results to {json_path} and {csv_path}")


if __name__ == "__main__":
    asyncio.run(main())
