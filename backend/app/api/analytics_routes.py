"""System telemetry, hardware capabilities, and real benchmarking/experiment routes."""

from __future__ import annotations

import csv
import io
import json
import subprocess
import tempfile
from pathlib import Path

import av
import numpy as np
import psutil
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.benchmark import run_pipeline_benchmark
from app.api.schemas import BenchmarkExperimentRequest
from app.audio.preprocessing import SAMPLE_RATE
from app.config import ROOT_DIR, detect_hardware
from app.database.engine import get_db
from app.database.models import BenchmarkRun, SpeechSession, TranscriptSegment, User, VocabularyTerm
from app.services.auth import get_current_user
from app.services.security import rate_limit_expensive
from app.speech.backends import INDIC_ASR_CATALOG
from app.speech.model_recommender import (
    MODEL_SPECS,
    recommend_model_configuration,
    run_short_hardware_calibration,
)
from app.speech.transcriber import get_shared_whisper_engine

router = APIRouter(prefix="/api", tags=["analytics"])


def _synthesize_test_speech_wav(text: str, add_noise_snr_db: float | None = None) -> np.ndarray:
    """Create or load a clearly labeled [SYNTHETIC] speech fixture for reproducible benchmarks."""
    fixture_wav = ROOT_DIR / "datasets" / "synthetic" / "en_demo_fixture.wav"
    audio: np.ndarray | None = None
    with tempfile.TemporaryDirectory() as tmpdir:
        aiff_path = Path(tmpdir) / "speech.aiff"
        try:
            subprocess.run(
                ["say", "-o", str(aiff_path), text],
                check=True,
                timeout=15,
            )
            container = av.open(str(aiff_path))
            resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
            chunks = []
            for frame in container.decode(audio=0):
                for r in resampler.resample(frame):
                    chunks.append(r.to_ndarray().reshape(-1).astype(np.float32))
            container.close()
            if chunks:
                audio = np.concatenate(chunks)
        except Exception:
            audio = None

    if audio is None and fixture_wav.exists():
        import soundfile as sf

        loaded, sr = sf.read(str(fixture_wav), dtype="float32")
        if loaded.ndim > 1:
            loaded = np.mean(loaded, axis=1)
        audio = loaded.astype(np.float32)

    if audio is None:
        t = np.linspace(0, 3.0, SAMPLE_RATE * 3, dtype=np.float32)
        audio = (0.12 * np.sin(2 * np.pi * 180 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t))).astype(
            np.float32
        )

    # Pad 0.5s silence before & after
    pad = np.zeros(int(0.5 * SAMPLE_RATE), dtype=np.float32)
    audio = np.concatenate([pad, audio, pad]).astype(np.float32)

    if add_noise_snr_db is not None:
        sig_rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
        noise_rms = sig_rms / (10.0 ** (add_noise_snr_db / 20.0))
        rng = np.random.default_rng(42)
        # Colored fan-like noise + white floor
        white = rng.normal(0.0, noise_rms, size=audio.shape).astype(np.float32)
        t_ax = np.arange(len(audio), dtype=np.float32) / SAMPLE_RATE
        hum = (0.4 * noise_rms * np.sin(2 * np.pi * 120 * t_ax)).astype(np.float32)
        audio = np.clip(audio + white + hum, -0.99, 0.99).astype(np.float32)

    return audio


@router.get("/system/hardware")
async def get_hardware_info() -> dict:
    hw = detect_hardware()
    engine = get_shared_whisper_engine()
    recommendation = recommend_model_configuration(hw)
    return {
        "hardware": hw.to_dict(),
        "speech_engine": {
            "backend": engine.backend,
            "model": engine.model_size,
            "compute_type": engine.compute_type,
            "loaded": engine.is_loaded,
            "last_error": engine.last_error,
        },
        "recommendation": recommendation,
        "model_catalog": MODEL_SPECS,
        "indic_research_catalog": INDIC_ASR_CATALOG,
        "runtime": {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memory_percent": psutil.virtual_memory().percent,
            "process_rss_mb": round(psutil.Process().memory_info().rss / (1024**2), 2),
        },
    }


@router.post("/system/calibrate", dependencies=[Depends(rate_limit_expensive)])
async def calibrate_system_hardware(
    languages: list[str] | None = None,
    desired_mode: str = "balanced",
    override_model: str | None = None,
    current_user: User = Depends(get_current_user),  # noqa: ARG001
) -> dict:
    """Execute a genuine short calibration pass on host hardware and recommend ASR settings."""
    import asyncio

    hw = detect_hardware()
    engine = get_shared_whisper_engine()
    calibration = await asyncio.to_thread(run_short_hardware_calibration, engine)
    recommendation = recommend_model_configuration(
        hw,
        expected_languages=languages or ["en"],
        desired_mode=desired_mode,
        measured_rtf=calibration["measured_rtf"],
        override_model=override_model,
    )
    return {"calibration": calibration, "recommendation": recommendation}


@router.get("/analytics/overview")
async def get_analytics_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return strictly measured metrics from actual user sessions and benchmark runs (no fabricated numbers)."""
    sess_res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.user_id == current_user.id,
            SpeechSession.is_demo.is_(False),
        )
    )
    real_sessions = sess_res.scalars().all()
    sess_ids = [s.id for s in real_sessions]

    latencies: list[float] = []
    confidences: list[float] = []
    snrs: list[float] = []
    langs: dict[str, int] = {}
    code_switched_count = 0
    total_segments = 0

    if sess_ids:
        seg_res = await db.execute(
            select(TranscriptSegment).where(TranscriptSegment.session_id.in_(sess_ids))
        )
        segs = seg_res.scalars().all()
        total_segments = len(segs)
        for seg in segs:
            if seg.inference_ms > 0:
                latencies.append(seg.inference_ms)
            if seg.confidence > 0:
                confidences.append(seg.confidence)
            if seg.snr_db != 0:
                snrs.append(seg.snr_db)
            langs[seg.language] = langs.get(seg.language, 0) + 1
            if seg.code_switched:
                code_switched_count += 1

    lat_arr = np.array(latencies, dtype=np.float64) if latencies else None
    runs_res = await db.execute(
        select(BenchmarkRun)
        .where(BenchmarkRun.user_id == current_user.id)
        .order_by(BenchmarkRun.created_at.desc())
    )
    runs = runs_res.scalars().all()

    return {
        "session_metrics": {
            "total_live_or_uploaded_sessions": len(real_sessions),
            "total_segments": total_segments,
            "code_switched_segments": code_switched_count,
            "median_latency_ms": round(float(np.median(lat_arr)), 1) if lat_arr is not None else None,
            "p95_latency_ms": round(float(np.percentile(lat_arr, 95)), 1) if lat_arr is not None else None,
            "avg_confidence": round(float(np.mean(confidences)), 3) if confidences else None,
            "avg_snr_db": round(float(np.mean(snrs)), 2) if snrs else None,
            "language_distribution": langs,
            "latency_series": [round(x, 1) for x in latencies[-40:]],
        },
        "benchmark_runs": [
            {
                "id": r.id,
                "name": r.name,
                "experiment_type": r.experiment_type,
                "is_synthetic_fixture": r.is_synthetic_fixture,
                "config": r.config_json,
                "metrics": r.metrics_json,
                "hardware": r.hardware_json,
                "notes": r.notes,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in runs
        ],
    }


@router.post("/analytics/run-experiment", dependencies=[Depends(rate_limit_expensive)])
async def run_experiment(
    payload: BenchmarkExperimentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Execute a genuine reproducible evaluation experiment on synthetic audio fixtures."""
    whisper = get_shared_whisper_engine()
    ref_en = "The demo is on Friday at 4 PM. Tejas, complete the backend API before Thursday evening."

    # Check if user has custom vocabulary terms for vocabulary ablation
    vocab_res = await db.execute(
        select(VocabularyTerm.term).where(VocabularyTerm.user_id == current_user.id)
    )
    vocab_terms = [r[0] for r in vocab_res.all()]
    vocab_prompt = ", ".join(vocab_terms) if vocab_terms else "Tejas, Speakify, WebSocket, FastAPI"

    configs: list[tuple[str, str, bool, float | None, str | None]] = []
    if payload.experiment_type == "fixed_vs_adaptive":
        configs = [
            ("[SYNTHETIC] Fixed-Window Baseline (2.0s)", "fixed", True, payload.noise_snr_db, None),
            ("[SYNTHETIC] Balanced Hybrid Engine + Reprocessing", "balanced", True, payload.noise_snr_db, None),
        ]
    elif payload.experiment_type == "fast_vs_balanced_vs_precision":
        configs = [
            ("[SYNTHETIC] Fast Mode (Low Latency)", "fast", True, payload.noise_snr_db, None),
            ("[SYNTHETIC] Balanced Mode (Hybrid Adaptive)", "balanced", True, payload.noise_snr_db, None),
            ("[SYNTHETIC] Precision Mode (Beam=4 Deep Context)", "precision", True, payload.noise_snr_db, None),
        ]
    elif payload.experiment_type == "noise_suppression_ablation":
        configs = [
            ("[SYNTHETIC] Noisy Room — Raw Audio (NS Off)", "adaptive", False, payload.noise_snr_db, None),
            ("[SYNTHETIC] Noisy Room — Spectral NS Enabled", "adaptive", True, payload.noise_snr_db, None),
        ]
    elif payload.experiment_type == "vocabulary_ablation":
        configs = [
            ("[SYNTHETIC] Vocabulary Prompting Disabled", "adaptive", True, None, None),
            ("[SYNTHETIC] Personalized Vocabulary Prompting Enabled", "adaptive", True, None, vocab_prompt),
        ]
    else:  # code_switched_vs_monolingual
        configs = [
            ("[SYNTHETIC] Quiet Clean English Baseline", "adaptive", True, None, None),
            ("[SYNTHETIC] Noisy Environment Adaptive Run", "adaptive", True, payload.noise_snr_db, vocab_prompt),
        ]

    created_runs: list[dict] = []
    for run_name, mode, ns_enabled, snr, prompt in configs:
        audio = _synthesize_test_speech_wav(ref_en, add_noise_snr_db=snr)
        res = await run_pipeline_benchmark(
            audio=audio,
            reference_text=ref_en,
            reference_language="en",
            mode=mode,
            noise_suppression=ns_enabled,
            vocabulary_prompt=prompt,
            whisper=whisper,
        )
        cfg = {
            "mode": mode,
            "noise_suppression": ns_enabled,
            "noise_snr_db": snr,
            "vocabulary_prompt_used": bool(prompt),
            "asr_backend": whisper.backend,
            "asr_model": whisper.model_size,
        }
        run = BenchmarkRun(
            user_id=current_user.id,
            name=run_name,
            experiment_type=payload.experiment_type,
            is_synthetic_fixture=True,
            config_json=cfg,
            metrics_json=res["metrics"],
            hardware_json=res["hardware"],
            notes=payload.notes or f"Hypothesis: {res['hypothesis']}",
        )
        db.add(run)
        await db.flush()
        created_runs.append(
            {
                "id": run.id,
                "name": run.name,
                "experiment_type": run.experiment_type,
                "is_synthetic_fixture": True,
                "config": cfg,
                "metrics": res["metrics"],
                "hypothesis": res["hypothesis"],
                "reference": ref_en,
                "created_at": run.created_at.isoformat() if run.created_at else None,
            }
        )

    return {"runs": created_runs}


@router.get("/analytics/export")
async def export_benchmarks(
    fmt: str = Query(default="json"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    res = await db.execute(
        select(BenchmarkRun)
        .where(BenchmarkRun.user_id == current_user.id)
        .order_by(BenchmarkRun.created_at.desc())
    )
    runs = res.scalars().all()
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "name",
                "experiment_type",
                "synthetic_fixture",
                "mode",
                "noise_suppression",
                "wer",
                "raw_wer",
                "cer",
                "critical_info_accuracy",
                "median_inference_ms",
                "p95_inference_ms",
                "median_e2e_ms",
                "p95_e2e_ms",
                "rtf",
                "avg_cpu_percent",
                "peak_memory_mb",
            ]
        )
        for r in runs:
            m = r.metrics_json or {}
            c = r.config_json or {}
            writer.writerow(
                [
                    r.id,
                    r.name,
                    r.experiment_type,
                    r.is_synthetic_fixture,
                    c.get("mode"),
                    c.get("noise_suppression"),
                    m.get("wer"),
                    m.get("raw_wer"),
                    m.get("cer"),
                    m.get("critical_info_accuracy"),
                    m.get("median_latency_ms"),
                    m.get("p95_latency_ms"),
                    m.get("median_e2e_ms"),
                    m.get("p95_e2e_ms"),
                    m.get("rtf"),
                    m.get("avg_cpu_percent"),
                    m.get("peak_memory_mb"),
                ]
            )
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="speakify_benchmarks.csv"'},
        )

    payload = [
        {
            "id": r.id,
            "name": r.name,
            "experiment_type": r.experiment_type,
            "is_synthetic_fixture": r.is_synthetic_fixture,
            "config": r.config_json,
            "metrics": r.metrics_json,
            "hardware": r.hardware_json,
            "notes": r.notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in runs
    ]
    return Response(
        content=json.dumps({"benchmark_runs": payload}, indent=2).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="speakify_benchmarks.json"'},
    )
