"""Hardware-aware ASR model recommendation & first-time short calibration benchmark."""

from __future__ import annotations

import numpy as np

from app.audio.preprocessing import SAMPLE_RATE
from app.config import HardwareProfile

MODEL_SPECS = [
    {
        "model": "tiny",
        "disk_mb": 75,
        "min_ram_gb": 4.0,
        "min_vram_gb": 1.0,
        "multilingual": True,
        "english_quality": "Fair (short/simple English)",
        "indic_quality": "Limited (transliterates Telugu)",
        "relative_speed": "Very Fast (~0.15x–0.4x CPU RTF)",
    },
    {
        "model": "base",
        "disk_mb": 145,
        "min_ram_gb": 4.0,
        "min_vram_gb": 1.5,
        "multilingual": True,
        "english_quality": "Good (everyday laptops)",
        "indic_quality": "Basic (may mix scripts)",
        "relative_speed": "Fast (~0.25x–0.65x CPU RTF)",
    },
    {
        "model": "small",
        "disk_mb": 490,
        "min_ram_gb": 8.0,
        "min_vram_gb": 2.5,
        "multilingual": True,
        "english_quality": "High (recommended English baseline)",
        "indic_quality": "Fair with constrained mode",
        "relative_speed": "Real-time on M-series/CUDA & modern CPUs",
    },
    {
        "model": "medium",
        "disk_mb": 1500,
        "min_ram_gb": 12.0,
        "min_vram_gb": 5.0,
        "multilingual": True,
        "english_quality": "Very High",
        "indic_quality": "Good (heavyweight CPU load)",
        "relative_speed": "Slower without GPU acceleration",
    },
    {
        "model": "large-v3-turbo-q4",
        "disk_mb": 480,
        "min_ram_gb": 12.0,
        "min_vram_gb": 3.5,
        "multilingual": True,
        "english_quality": "Excellent",
        "indic_quality": "High native Telugu/Hindi/Tamil preservation",
        "relative_speed": "0.9x–1.7x RTF on Apple M4 MLX (best in Precision / Upload)",
    },
    {
        "model": "large-v3-turbo",
        "disk_mb": 1600,
        "min_ram_gb": 16.0,
        "min_vram_gb": 6.0,
        "multilingual": True,
        "english_quality": "Excellent",
        "indic_quality": "Highest code-switched accuracy",
        "relative_speed": "High-VRAM GPU or High Accuracy Recording mode",
    },
]


def recommend_model_configuration(
    hw: HardwareProfile,
    *,
    expected_languages: list[str] | None = None,
    desired_mode: str = "balanced",
    measured_rtf: float | None = None,
    override_model: str | None = None,
) -> dict:
    """Select an appropriate model & processing mode using hardware, calibration RTF, and languages."""
    langs = [lang.lower() for lang in (expected_languages or ["en"]) if lang]
    is_multilingual = len(langs) > 1 or any(lang not in ("en", "en-us", "en-gb") for lang in langs)

    if override_model:
        chosen = override_model
        if is_multilingual and chosen.endswith(".en"):
            # Never silently downgrade multilingual users onto English-only weights
            chosen = chosen[:-3]
    elif hw.mlx_available:
        if is_multilingual and desired_mode in ("precision", "high_accuracy_recording"):
            chosen = "large-v3-turbo-q4"
        elif hw.ram_available_gb >= 6.0 or hw.ram_total_gb >= 12.0:
            chosen = "small"
        else:
            chosen = "base"
    elif hw.cuda_available:
        if is_multilingual and hw.gpu_vram_gb >= 6.0 and desired_mode in ("precision", "high_accuracy_recording"):
            chosen = "large-v3-turbo"
        elif hw.gpu_vram_gb >= 3.0:
            chosen = "small"
        else:
            chosen = "base"
    else:
        # Pure CPU laptop cross-platform policy using measured RTF & available RAM
        if measured_rtf is not None and measured_rtf > 1.15:
            chosen = "tiny" if hw.ram_available_gb < 4.0 else "base"
        elif hw.ram_total_gb >= 12.0 and hw.cpu_cores_physical >= 4:
            chosen = "small" if desired_mode != "fast" else "base"
        elif hw.ram_total_gb >= 6.0:
            chosen = "base"
        else:
            chosen = "tiny"

    rec_mode = desired_mode
    delayed_advisory = False
    if measured_rtf is not None and measured_rtf > 1.05 and desired_mode not in ("high_accuracy_recording",):
        rec_mode = "high_accuracy_recording"
        delayed_advisory = True

    spec = next((s for s in MODEL_SPECS if s["model"] == chosen), MODEL_SPECS[2])
    disk_ok = hw.free_disk_gb >= max(1.0, (spec["disk_mb"] / 1024.0) * 2.0)

    tradeoff = (
        f"Recommended '{chosen}' on '{hw.recommended_backend}' ({hw.recommended_compute_type}). "
        f"{spec['english_quality']}; Indic: {spec['indic_quality']}. "
        + (
            "Measured RTF > 1.0x — High Accuracy Recording or Balanced without partials is advised to prevent drops."
            if delayed_advisory
            else "Supports responsive live captions within host compute budget."
        )
    )

    return {
        "recommended_model": chosen,
        "recommended_backend": hw.recommended_backend,
        "recommended_compute_type": hw.recommended_compute_type,
        "recommended_mode": rec_mode,
        "delayed_mode_advisory": delayed_advisory,
        "multilingual_safe": True,
        "disk_mb_estimate": spec["disk_mb"],
        "disk_space_sufficient": disk_ok,
        "tradeoff_summary": tradeoff,
        "catalog": MODEL_SPECS,
    }


def run_short_hardware_calibration(engine) -> dict:
    """Execute a genuine 1.5s synthetic speech calibration pass to measure actual host RTF."""
    t = np.linspace(0.0, 1.5, int(1.5 * SAMPLE_RATE), endpoint=False)
    sample = (0.12 * np.sin(2.0 * np.pi * 200.0 * t)).astype(np.float32)
    res = engine.transcribe(sample, language="en", constraint_mode="single", expected_languages=["en"], primary_language="en")
    rtf = round((res.inference_ms / 1000.0) / 1.5, 3)
    return {
        "calibration_clip_sec": 1.5,
        "inference_ms": res.inference_ms,
        "measured_rtf": rtf,
        "backend_used": res.backend_used,
        "model_used": res.model_used,
        "fallback_triggered": getattr(res, "fallback_triggered", False),
    }
