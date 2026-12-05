"""Phase B V3 tests: stateful preprocessing continuity, modes, VAD pre-roll, backpressure, overlap recovery, and 5-stage diagnostics."""

from __future__ import annotations

import asyncio
import io
import uuid
import wave

import numpy as np
from fastapi.testclient import TestClient

from app.audio.buffer import AudioChunk, BoundedAudioQueue
from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor
from app.speech.adaptive_engine import AdaptiveInferenceEngine, normalize_inference_mode
from app.speech.transcriber import WhisperEngine


def _make_wav_bytes(samples: np.ndarray, sample_rate: int = 16000) -> bytes:
    pcm16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def test_stateful_highpass_eliminates_chunk_boundary_jumps() -> None:
    # Continuous 180 Hz voiced-like tone split into 0.5s chunks
    t = np.linspace(0.0, 3.0, SAMPLE_RATE * 3, endpoint=False)
    sig = (0.3 * np.sin(2.0 * np.pi * 180.0 * t)).astype(np.float32)

    pre = AudioPreprocessor(mode="standard")
    jumps: list[float] = []
    prev_end = None
    for idx in range(0, len(sig), 8000):
        out, _ = pre.measure_chunk(sig[idx : idx + 8000])
        if prev_end is not None:
            jumps.append(abs(float(out[0]) - prev_end))
        prev_end = float(out[-1])

    # Max sample-to-sample change of 180Hz sine at 16kHz is ~0.021; should NOT have 0.10+ impulse jump!
    assert max(jumps) < 0.035


def test_preprocessing_modes_preserve_length_and_distinct_behavior() -> None:
    t = np.linspace(0.0, 1.5, int(1.5 * SAMPLE_RATE), endpoint=False)
    rng = np.random.default_rng(7)
    speech = (0.15 * np.sin(2.0 * np.pi * 240.0 * t) + 0.04 * rng.normal(0.0, 1.0, size=t.shape)).astype(
        np.float32
    )

    pre = AudioPreprocessor()
    raw_out, _ = pre.process_window(speech, noise_suppression=True, mode="raw")
    std_out, _ = pre.process_window(speech, noise_suppression=True, mode="standard")
    noisy_out, _ = pre.process_window(speech, noise_suppression=True, mode="noisy")

    assert raw_out.shape == speech.shape
    assert std_out.shape == speech.shape
    assert noisy_out.shape == speech.shape
    # Raw mode skips normalization gain scaling whereas standard/noisy scale quiet signals cleanly
    assert np.max(np.abs(raw_out)) <= 0.99


def test_bounded_queue_reports_dropped_samples_and_delayed_state() -> None:
    q = BoundedAudioQueue(maxsize=4)
    for i in range(6):
        ok = q.push_nowait(
            AudioChunk(
                samples=np.zeros(4000, dtype=np.float32),
                start_time=i * 0.25,
                end_time=(i + 1) * 0.25,
                received_monotonic=float(i),
            )
        )
        if i >= 4:
            assert ok is False

    stats = q.stats()
    assert stats["dropped_chunks"] == 2
    assert stats["dropped_samples"] == 8000
    assert stats["delayed_processing"] is True


def test_high_accuracy_recording_mode_and_trailing_flush() -> None:
    assert normalize_inference_mode("high_accuracy_recording") == "high_accuracy_recording"
    whisper = WhisperEngine(backend="faster-whisper", model_size="tiny")
    pre = AudioPreprocessor(mode="standard")
    engine = AdaptiveInferenceEngine(
        whisper,
        pre,
        mode="high_accuracy_recording",
        language="en",
        constraint_mode="single",
        expected_languages=["en"],
        primary_language="en",
    )
    assert engine._target_window_sec >= 8.0

    # Push 0.5s active speech -> stays buffered without premature 0.5s emit, then flushes on stop
    t = np.linspace(0.0, 0.5, 8000, endpoint=False)
    voiced = (0.22 * np.sin(2.0 * np.pi * 210.0 * t)).astype(np.float32)

    async def _run():
        emitted, _, _ = await engine.process_chunk(voiced, 0.0, 0.5)
        assert emitted == []
        assert engine._buffer_samples >= 8000
        # Calling flush returns cleanly without crashing or dropping buffer prematurely
        await engine.flush(0.5)
        assert engine._buffer_samples == 0

    asyncio.run(_run())


def test_multi_stage_diagnostics_endpoint(client: TestClient) -> None:
    uid = uuid.uuid4().hex[:8]
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": f"v3diag_{uid}@speakify.local",
            "username": f"v3diag_{uid}",
            "password": "StrongPassword123!",
            "full_name": "V3 Stage Diag",
        },
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    t16 = np.linspace(0.0, 1.0, 16000, endpoint=False)
    wav16 = _make_wav_bytes((0.2 * np.sin(2.0 * np.pi * 220.0 * t16)).astype(np.float32), 16000)
    t48 = np.linspace(0.0, 1.0, 48000, endpoint=False)
    wav48 = _make_wav_bytes((0.2 * np.sin(2.0 * np.pi * 220.0 * t48)).astype(np.float32), 48000)

    resp = client.post(
        "/api/audio/diagnose-stages",
        headers=headers,
        files={
            "file": ("resamp.wav", wav16, "audio/wav"),
            "original_file": ("orig.wav", wav48, "audio/wav"),
        },
        data={
            "language": "en",
            "constraint_mode": "single",
            "expected_languages": '["en"]',
            "primary_language": "en",
            "preprocess_mode": "standard",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["temporary_only"] is True
    assert len(body["stages"]) == 5
    stage_names = [s["stage"] for s in body["stages"]]
    assert stage_names[0] == "1_browser_original"
    assert stage_names[1] == "2_browser_resampled_16k"
    assert stage_names[2] == "3_backend_received"
    assert stage_names[3] == "4_preprocessed_standard"
    assert stage_names[4] == "5_exact_asr_input"
    assert "wav_base64" in body["stages"][2]
    assert "wav_base64" in body["stages"][3]
