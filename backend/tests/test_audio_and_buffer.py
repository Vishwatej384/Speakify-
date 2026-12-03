"""Tests for audio preprocessing, silence/noise/clipping handling, and bounded backpressure."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.audio.buffer import AudioChunk, BoundedAudioQueue, ConsentedWavWriter
from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor


def test_silent_audio_preprocessing() -> None:
    pre = AudioPreprocessor()
    silence = np.zeros(SAMPLE_RATE, dtype=np.float32)
    out, metrics = pre.process(silence, noise_suppression=True)
    assert out.shape == silence.shape
    assert not metrics.is_speech
    assert metrics.quality_label == "silent"
    assert metrics.clipping_ratio == 0.0


def test_noisy_speech_snr_and_suppression() -> None:
    pre = AudioPreprocessor()
    t = np.linspace(0, 1.0, SAMPLE_RATE, dtype=np.float32)
    # First seed noise floor with stationary hum
    noise_only = 0.03 * np.sin(2 * np.pi * 120 * t) + np.random.default_rng(1).normal(0, 0.02, SAMPLE_RATE)
    pre.process(noise_only.astype(np.float32), noise_suppression=True)

    # Speech-like modulated 440Hz + 880Hz signal + noise
    speech = 0.25 * np.sin(2 * np.pi * 440 * t) + 0.15 * np.sin(2 * np.pi * 880 * t)
    noisy = (speech + noise_only).astype(np.float32)
    out, metrics = pre.process(noisy, noise_suppression=True)
    assert out.dtype == np.float32
    assert metrics.snr_db > 5.0


def test_clipping_detection() -> None:
    pre = AudioPreprocessor()
    clipped = np.ones(SAMPLE_RATE // 2, dtype=np.float32)
    _, metrics = pre.process(clipped, noise_suppression=False)
    assert metrics.clipping_ratio > 0.5
    assert metrics.quality_label == "clipping"


@pytest.mark.asyncio
async def test_bounded_audio_queue_backpressure() -> None:
    q = BoundedAudioQueue(maxsize=3)
    for i in range(5):
        chunk = AudioChunk(
            samples=np.full(160, float(i), dtype=np.float32),
            start_time=float(i),
            end_time=float(i + 1),
            received_monotonic=float(i),
        )
        q.push_nowait(chunk)

    assert q.depth == 3
    assert q.dropped_chunks == 2
    assert q.total_enqueued == 5

    # Oldest 2 chunks (0, 1) were dropped; remaining are 2, 3, 4
    first = await q.get()
    assert first is not None and float(first.samples[0]) == 2.0


def test_consented_wav_writer(tmp_path: Path) -> None:
    out_wav = tmp_path / "consent.wav"
    writer = ConsentedWavWriter(out_wav, sample_rate=SAMPLE_RATE)
    writer.write(np.zeros(1600, dtype=np.float32))
    writer.close()
    assert out_wav.exists() and out_wav.stat().st_size > 44
