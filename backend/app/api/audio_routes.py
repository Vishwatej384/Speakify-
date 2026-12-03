"""Pre-session microphone diagnostics and local test-clip verification endpoints."""

from __future__ import annotations

import asyncio
import io
import json
import wave

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor
from app.database.models import User
from app.services.auth import get_current_user
from app.services.security import rate_limit_expensive
from app.speech.transcriber import get_shared_whisper_engine

router = APIRouter(prefix="/api/audio", tags=["audio-diagnostics"])


def _decode_wav_bytes(raw: bytes) -> tuple[np.ndarray, int]:
    """Read WAV PCM16/PCM32 mono/stereo bytes and return float32 16kHz mono."""
    try:
        with wave.open(io.BytesIO(raw), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid WAV clip: {exc}") from exc

    if sampwidth == 2:
        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        arr = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise HTTPException(status_code=400, detail="Unsupported WAV sample width")

    if n_channels > 1:
        arr = arr.reshape(-1, n_channels).mean(axis=1)

    if sr != SAMPLE_RATE and arr.size > 0:
        # Linear resample to 16 kHz
        target_len = max(1, int(round(arr.size * SAMPLE_RATE / sr)))
        x_old = np.linspace(0.0, 1.0, arr.size)
        x_new = np.linspace(0.0, 1.0, target_len)
        arr = np.interp(x_new, x_old, arr).astype(np.float32)

    return arr.astype(np.float32), SAMPLE_RATE


@router.post("/test-transcribe", dependencies=[Depends(rate_limit_expensive)])
async def diagnose_and_test_transcribe(
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    constraint_mode: str = Form(default="single"),
    expected_languages: str = Form(default='["en"]'),
    primary_language: str = Form(default="en"),
    noise_suppression: bool = Form(default=True),
    current_user: User = Depends(get_current_user),  # noqa: ARG001
) -> dict:
    """Measure genuine audio quality metrics and verify transcription on a short local test clip."""
    raw = await file.read()
    if len(raw) == 0 or len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Test clip must be between 1 byte and 5 MB")

    try:
        expected_list = json.loads(expected_languages)
        if not isinstance(expected_list, list) or not expected_list:
            expected_list = [primary_language]
    except Exception:
        expected_list = [primary_language]

    audio, _ = _decode_wav_bytes(raw)
    if audio.size < int(0.4 * SAMPLE_RATE):
        raise HTTPException(status_code=400, detail="Test clip is shorter than 0.4 seconds")

    pre = AudioPreprocessor()
    processed, metrics = pre.process(audio, noise_suppression=noise_suppression)

    rms_dbfs = round(float(20.0 * np.log10(max(metrics.rms, 1e-6))), 1)
    peak_dbfs = round(float(20.0 * np.log10(max(metrics.peak, 1e-6))), 1)

    warnings: list[str] = []
    if metrics.clipping_ratio > 0.01 or metrics.peak >= 0.98:
        warnings.append("Microphone input is clipping.")
    if not metrics.is_speech and metrics.rms < 0.008:
        warnings.append("No speech detected.")
    elif metrics.rms < 0.018:
        warnings.append("Your microphone input is too quiet. Move closer to the microphone.")
    if metrics.snr_db < 7.0 and metrics.is_speech:
        warnings.append("Excessive background noise detected.")

    speech_frame_ratio = 1.0 if metrics.is_speech else 0.05
    whisper = get_shared_whisper_engine()
    res = await asyncio.to_thread(
        whisper.transcribe,
        processed,
        language=language,
        constraint_mode=constraint_mode,
        expected_languages=expected_list,
        primary_language=primary_language,
        snr_db=metrics.snr_db,
        speech_frame_ratio=speech_frame_ratio,
        rms=metrics.rms,
    )

    return {
        "diagnostics": {
            **metrics.to_dict(),
            "rms_dbfs": rms_dbfs,
            "peak_dbfs": peak_dbfs,
            "duration_sec": round(audio.size / SAMPLE_RATE, 2),
            "warnings": warnings,
        },
        "transcription": {
            "text": res.text,
            "language": res.language,
            "confidence": res.confidence,
            "unexpected_script": res.unexpected_script,
            "unexpected_scripts_found": res.unexpected_scripts_found,
            "silence_hallucination_filtered": res.silence_hallucination_filtered,
            "inference_ms": res.inference_ms,
            "backend_used": res.backend_used,
            "model_used": res.model_used,
            "language_diagnostics": res.language_diagnostics,
        },
    }
