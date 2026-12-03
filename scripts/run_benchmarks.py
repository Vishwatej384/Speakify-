#!/usr/bin/env python3
"""Reproducible CLI benchmark runner for Speakify (Apple M4 MLX & CPU Faster-Whisper)."""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.analytics.benchmark import run_pipeline_benchmark  # noqa: E402
from app.audio.preprocessing import SAMPLE_RATE  # noqa: E402
from app.config import detect_hardware  # noqa: E402
from app.speech.transcriber import WhisperEngine  # noqa: E402


def _add_noise(audio: np.ndarray, snr_db: float) -> np.ndarray:
    sig_rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
    noise_rms = sig_rms / (10.0 ** (snr_db / 20.0))
    rng = np.random.default_rng(42)
    white = rng.normal(0.0, noise_rms, size=audio.shape).astype(np.float32)
    t_ax = np.arange(len(audio), dtype=np.float32) / SAMPLE_RATE
    hum = (0.4 * noise_rms * np.sin(2 * np.pi * 120 * t_ax)).astype(np.float32)
    return np.clip(audio + white + hum, -0.99, 0.99).astype(np.float32)


async def main() -> None:
    out_dir = ROOT / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    hw = detect_hardware()

    en_audio, _ = sf.read(ROOT / "datasets" / "synthetic" / "en_demo_fixture.wav", dtype="float32")
    te_audio, _ = sf.read(
        ROOT / "datasets" / "synthetic" / "te_en_code_switched_fixture.wav", dtype="float32"
    )
    ms_audio, _ = sf.read(
        ROOT / "datasets" / "synthetic" / "multi_speaker_overlap_fixture.wav", dtype="float32"
    )

    en_ref = "The demo is on Friday at 4 PM. Tejas, complete the backend API before Thursday evening."
    te_ref = "The demo is on Friday. వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను."
    ms_ref = (
        "Good afternoon everyone. Let us finalize the API deadline for Friday. "
        "Sure, I will share the accessibility checklist before five PM tomorrow."
    )
    ms_turns = [(0.5, 5.6, "Speaker 1"), (6.13, 10.2, "Speaker 2")]

    # Warm engines based on host capability
    models_to_run: list[tuple[str, str, WhisperEngine]] = []
    if hw.mlx_available:
        for sz in ("tiny", "base", "small", "large-v3-turbo"):
            eng = WhisperEngine(backend="mlx", model_size=sz)
            eng.warm_up()
            models_to_run.append(("mlx", sz, eng))
    else:
        eng = WhisperEngine(backend="faster-whisper", model_size="small")
        eng.warm_up()
        models_to_run.append(("faster-whisper", "small", eng))

    results: list[dict] = []

    for backend, sz, eng in models_to_run:
        # 1. English Quiet Fixed vs Adaptive
        for mode in ("fixed", "adaptive"):
            res = await run_pipeline_benchmark(
                audio=en_audio,
                reference_text=en_ref,
                reference_language="en",
                mode=mode,
                noise_suppression=True,
                vocabulary_prompt="Tejas, Speakify, backend API",
                whisper=eng,
            )
            results.append({"name": f"{backend}_{sz}_en_{mode}", "synthetic": True, **res})

        # 2. Noisy 6dB NS Off vs NS On (using small / primary streaming model)
        if sz == "small":
            noisy_en = _add_noise(en_audio, 6.0)
            for ns in (False, True):
                res = await run_pipeline_benchmark(
                    audio=noisy_en,
                    reference_text=en_ref,
                    reference_language="en",
                    mode="adaptive",
                    noise_suppression=ns,
                    vocabulary_prompt="Tejas, Speakify, backend API",
                    whisper=eng,
                )
                results.append(
                    {"name": f"{backend}_{sz}_noisy6db_ns_{'on' if ns else 'off'}", "synthetic": True, **res}
                )

            # 3. Multi-speaker DER check (non-overlap prefix 0..10.5s)
            res_ms = await run_pipeline_benchmark(
                audio=ms_audio[: int(10.5 * SAMPLE_RATE)],
                reference_text=ms_ref,
                reference_language="en",
                mode="adaptive",
                noise_suppression=True,
                whisper=eng,
                reference_turns=ms_turns,
            )
            results.append({"name": f"{backend}_{sz}_multispeaker_der", "synthetic": True, **res_ms})

        # 4. Telugu-English Code-Switched Adaptive
        res_te = await run_pipeline_benchmark(
            audio=te_audio,
            reference_text=te_ref,
            reference_language="mixed",
            mode="adaptive",
            noise_suppression=True,
            vocabulary_prompt="Tejas, Speakify, demo, Friday" if sz in ("tiny", "base", "small") else "Tejas, Speakify, వీడియో, గురువారం",
            whisper=eng,
        )
        results.append({"name": f"{backend}_{sz}_te_en_adaptive", "synthetic": True, **res_te})

    json_path = out_dir / "latest_benchmark.json"
    json_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_path = out_dir / "latest_benchmark.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "name",
                "wer",
                "raw_wer",
                "cer",
                "critical_info_accuracy",
                "der",
                "median_inference_ms",
                "p95_inference_ms",
                "median_e2e_ms",
                "p95_e2e_ms",
                "rtf",
                "hypothesis",
            ]
        )
        for r in results:
            m = r["metrics"]
            w.writerow(
                [
                    r["name"],
                    m["wer"],
                    m["raw_wer"],
                    m["cer"],
                    m["critical_info_accuracy"],
                    m["der"],
                    m["median_latency_ms"],
                    m["p95_latency_ms"],
                    m["median_e2e_ms"],
                    m["p95_e2e_ms"],
                    m["rtf"],
                    r["hypothesis"],
                ]
            )

    print(f"Saved {len(results)} benchmark rows to {csv_path}")


if __name__ == "__main__":
    asyncio.run(main())
