"""Tests for speaker diarization attribution and honest translation failure handling."""

from __future__ import annotations

import numpy as np
import pytest

from app.audio.preprocessing import SAMPLE_RATE
from app.diarization.diarizer import OnlineSpeakerDiarizer
from app.translation.translator import LocalTranslator


def test_diarizer_distinguishes_voices_and_overlap() -> None:
    diarizer = OnlineSpeakerDiarizer(similarity_threshold=0.88)
    t = np.linspace(0, 1.0, SAMPLE_RATE, dtype=np.float32)

    # Voice A: lower fundamental & 2nd harmonic
    voice_a = (0.2 * np.sin(2 * np.pi * 130 * t) + 0.1 * np.sin(2 * np.pi * 260 * t)).astype(np.float32)
    # Voice B: higher pitch & brighter upper harmonics
    voice_b = (0.2 * np.sin(2 * np.pi * 290 * t) + 0.15 * np.sin(2 * np.pi * 1450 * t)).astype(np.float32)

    a1 = diarizer.assign_speaker(voice_a)
    a2 = diarizer.assign_speaker(voice_a)
    b1 = diarizer.assign_speaker(voice_b)
    overlap = diarizer.assign_speaker(voice_a, overlapping_speech=True)

    assert a1.speaker_label == "Speaker 1"
    assert a2.speaker_label == "Speaker 1"
    assert b1.speaker_label == "Speaker 2"
    assert overlap.speaker_label == "Speaker unclear"
    assert overlap.speaker_uncertain is True


def test_annotated_multispeaker_overlap_fixture() -> None:
    from pathlib import Path

    import soundfile as sf

    from app.analytics.benchmark import compute_der
    from app.audio.preprocessing import AudioPreprocessor

    fixture = Path(__file__).resolve().parents[2] / "datasets" / "synthetic" / "multi_speaker_overlap_fixture.wav"
    if not fixture.exists():
        pytest.skip("Synthetic multi-speaker fixture not present")

    full, _ = sf.read(str(fixture), dtype="float32")
    s1 = full[int(0.5 * SAMPLE_RATE) : int(5.6 * SAMPLE_RATE)]
    s2 = full[int(6.13 * SAMPLE_RATE) : int(10.2 * SAMPLE_RATE)]
    ov = full[int(10.75 * SAMPLE_RATE) : int(12.75 * SAMPLE_RATE)]

    pre = AudioPreprocessor()
    diar = OnlineSpeakerDiarizer()

    p1, m1 = pre.process(s1, noise_suppression=False)
    a1 = diar.assign_speaker(p1, overlapping_speech=m1.overlapping_speech)
    p2, m2 = pre.process(s2, noise_suppression=False)
    a2 = diar.assign_speaker(p2, overlapping_speech=m2.overlapping_speech)
    po, mo = pre.process(ov, noise_suppression=False)
    ao = diar.assign_speaker(po, overlapping_speech=mo.overlapping_speech)

    assert m1.overlapping_speech is False
    assert m2.overlapping_speech is False
    assert mo.overlapping_speech is True
    assert ao.speaker_label == "Speaker unclear"
    der = compute_der([(0.5, 5.6, "Rishi"), (6.13, 10.2, "Tara")], [(0.5, 5.6, a1.speaker_label), (6.13, 10.2, a2.speaker_label)])
    assert der == 0.0


@pytest.mark.asyncio
async def test_translator_honest_unavailability_or_passthrough() -> None:
    translator = LocalTranslator()
    # Same language monolingual passthrough
    same = await translator.translate("Hello world", source_lang="en", target_lang="en")
    assert same.translated_text == "Hello world"
    assert same.uncertain is False

    # Unsupported target reports uncertainty clearly
    unsup = await translator.translate("Hello", source_lang="en", target_lang="xx")
    assert unsup.translated_text is None
    assert unsup.uncertain is True
    assert unsup.note is not None
