"""Pre-session microphone diagnostics, 5-stage pipeline inspection, and temporary test-clip verification."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import wave

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from scipy import signal

from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor, PreprocessingMode
from app.database.models import User
from app.services.auth import get_current_user
from app.services.security import rate_limit_expensive
from app.speech.transcriber import get_shared_whisper_engine

router = APIRouter(prefix="/api/audio", tags=["audio-diagnostics"])


def _decode_wav_bytes_detailed(raw: bytes) -> tuple[np.ndarray, int, int]:
    """Read WAV PCM16/PCM32 mono/stereo bytes and return (float32 16kHz mono, orig_sr, raw_samples)."""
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

    orig_samples = int(arr.size)
    if sr != SAMPLE_RATE and arr.size > 0:
        from math import gcd

        g = gcd(int(SAMPLE_RATE), int(sr))
        arr = signal.resample_poly(arr, int(SAMPLE_RATE) // g, int(sr) // g).astype(np.float32)

    return arr.astype(np.float32), int(sr), orig_samples


def _decode_wav_bytes(raw: bytes) -> tuple[np.ndarray, int]:
    audio, _, _ = _decode_wav_bytes_detailed(raw)
    return audio, SAMPLE_RATE


def _encode_wav_base64(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> str:
    pcm16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _summarize_audio_stage(
    name: str,
    samples: np.ndarray,
    sample_rate: int,
    metrics: dict | None = None,
    *,
    include_b64: bool = False,
) -> dict:
    rms = float(np.sqrt(np.mean(samples**2) + 1e-12)) if samples.size > 0 else 0.0
    peak = float(np.max(np.abs(samples))) if samples.size > 0 else 0.0
    clipping = float(np.mean(np.abs(samples) >= 0.98)) if samples.size > 0 else 0.0
    info = {
        "stage": name,
        "sample_rate": sample_rate,
        "sample_count": int(samples.size),
        "duration_sec": round(samples.size / max(sample_rate, 1), 3),
        "rms_dbfs": round(float(20.0 * np.log10(max(rms, 1e-6))), 1),
        "peak_dbfs": round(float(20.0 * np.log10(max(peak, 1e-6))), 1),
        "clipping_ratio": round(clipping, 5),
    }
    if metrics:
        info.update(metrics)
    if include_b64 and samples.size > 0:
        info["wav_base64"] = _encode_wav_base64(samples, sample_rate)
    return info


@router.post("/test-transcribe", dependencies=[Depends(rate_limit_expensive)])
async def diagnose_and_test_transcribe(
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    constraint_mode: str = Form(default="single"),
    expected_languages: str = Form(default='["en"]'),
    primary_language: str = Form(default="en"),
    noise_suppression: bool = Form(default=True),
    preprocess_mode: PreprocessingMode = Form(default="standard"),
    current_user: User = Depends(get_current_user),  # noqa: ARG001
) -> dict:
    """Measure genuine audio quality metrics and verify transcription on a temporary local test clip."""
    raw = await file.read()
    if len(raw) == 0 or len(raw) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Test clip must be between 1 byte and 8 MB")

    try:
        expected_list = json.loads(expected_languages)
        if not isinstance(expected_list, list) or not expected_list:
            expected_list = [primary_language]
    except Exception:
        expected_list = [primary_language]

    audio, orig_sr, orig_samples = _decode_wav_bytes_detailed(raw)
    if audio.size < int(0.4 * SAMPLE_RATE):
        raise HTTPException(status_code=400, detail="Test clip is shorter than 0.4 seconds")

    pre = AudioPreprocessor(mode=preprocess_mode)
    processed, metrics = pre.process_window(
        audio, noise_suppression=noise_suppression, mode=preprocess_mode
    )

    rms_dbfs = round(float(20.0 * np.log10(max(metrics.rms, 1e-6))), 1)
    peak_dbfs = round(float(20.0 * np.log10(max(metrics.peak, 1e-6))), 1)

    warnings: list[str] = []
    if metrics.clipping_ratio > 0.01 or metrics.peak >= 0.98:
        warnings.append("Audio is clipping. Lower microphone gain or move back.")
    if not metrics.is_speech and metrics.rms < 0.006:
        warnings.append("No speech detected. Check mute switch or wrong microphone selected.")
    elif metrics.rms < 0.015:
        warnings.append("Microphone input is too quiet. Move closer or verify input device.")
    if metrics.snr_db < 7.0 and metrics.is_speech:
        warnings.append("Excessive background noise detected. Try Noisy Environment preprocessing.")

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
            "sample_rate": SAMPLE_RATE,
            "sample_count": int(audio.size),
            "received_sample_rate": orig_sr,
            "received_sample_count": orig_samples,
            "preprocess_mode": preprocess_mode,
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


@router.post("/diagnose-stages", dependencies=[Depends(rate_limit_expensive)])
async def diagnose_audio_pipeline_stages(
    file: UploadFile = File(..., description="Browser resampled 16kHz mono WAV clip"),
    original_file: UploadFile | None = File(default=None, description="Optional raw browser rate WAV clip"),
    language: str = Form(default="en"),
    constraint_mode: str = Form(default="single"),
    expected_languages: str = Form(default='["en"]'),
    primary_language: str = Form(default="en"),
    noise_suppression: bool = Form(default=True),
    preprocess_mode: PreprocessingMode = Form(default="standard"),
    include_audio_previews: bool = Form(default=True),
    current_user: User = Depends(get_current_user),  # noqa: ARG001
) -> dict:
    """Compare raw browser capture, resampled audio, backend received, preprocessed, and exact ASR input without saving to disk."""
    raw_16k_bytes = await file.read()
    if len(raw_16k_bytes) == 0 or len(raw_16k_bytes) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Diagnostic clip must be 1 byte to 8 MB")

    try:
        expected_list = json.loads(expected_languages)
        if not isinstance(expected_list, list) or not expected_list:
            expected_list = [primary_language]
    except Exception:
        expected_list = [primary_language]

    recv_audio, recv_sr, recv_samples = _decode_wav_bytes_detailed(raw_16k_bytes)
    if recv_audio.size < int(0.4 * SAMPLE_RATE):
        raise HTTPException(status_code=400, detail="Diagnostic clip is shorter than 0.4 seconds")

    stages: list[dict] = []
    if original_file is not None:
        orig_bytes = await original_file.read()
        if orig_bytes:
            with wave.open(io.BytesIO(orig_bytes), "rb") as wf:
                osr = wf.getframerate()
                frames = wf.readframes(wf.getnframes())
                n_ch = wf.getnchannels()
                orig_arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                if n_ch > 1:
                    orig_arr = orig_arr.reshape(-1, n_ch).mean(axis=1)
            stages.append(
                _summarize_audio_stage("1_browser_original", orig_arr, osr, include_b64=False)
            )

    stages.append(
        _summarize_audio_stage(
            "2_browser_resampled_16k",
            recv_audio,
            recv_sr,
            {"received_sample_count": recv_samples},
            include_b64=False,
        )
    )

    pre = AudioPreprocessor(mode=preprocess_mode)
    raw_processed, raw_metrics = pre.process_window(recv_audio, noise_suppression=False, mode="raw", normalize=False)
    pre_processed, pre_metrics = pre.process_window(
        recv_audio, noise_suppression=noise_suppression, mode=preprocess_mode, normalize=True
    )

    stages.append(
        _summarize_audio_stage(
            "3_backend_received",
            recv_audio,
            SAMPLE_RATE,
            raw_metrics.to_dict(),
            include_b64=include_audio_previews,
        )
    )
    stages.append(
        _summarize_audio_stage(
            f"4_preprocessed_{preprocess_mode}",
            pre_processed,
            SAMPLE_RATE,
            pre_metrics.to_dict(),
            include_b64=include_audio_previews,
        )
    )

    whisper = get_shared_whisper_engine()
    raw_res, pre_res = await asyncio.gather(
        asyncio.to_thread(
            whisper.transcribe,
            raw_processed,
            language=language,
            constraint_mode=constraint_mode,
            expected_languages=expected_list,
            primary_language=primary_language,
            snr_db=raw_metrics.snr_db,
        ),
        asyncio.to_thread(
            whisper.transcribe,
            pre_processed,
            language=language,
            constraint_mode=constraint_mode,
            expected_languages=expected_list,
            primary_language=primary_language,
            snr_db=pre_metrics.snr_db,
        ),
    )

    stages.append(
        _summarize_audio_stage(
            "5_exact_asr_input",
            pre_processed,
            SAMPLE_RATE,
            {
                "asr_text": pre_res.text,
                "asr_confidence": pre_res.confidence,
                "asr_language": pre_res.language,
                "inference_ms": pre_res.inference_ms,
                "raw_asr_text_for_comparison": raw_res.text,
                "raw_asr_confidence": raw_res.confidence,
            },
            include_b64=False,
        )
    )

    return {
        "temporary_only": True,
        "preprocess_mode": preprocess_mode,
        "stages": stages,
        "asr_comparison": {
            "raw_text": raw_res.text,
            "raw_confidence": raw_res.confidence,
            "preprocessed_text": pre_res.text,
            "preprocessed_confidence": pre_res.confidence,
            "language": pre_res.language,
            "unexpected_script": pre_res.unexpected_script,
        },
    }
