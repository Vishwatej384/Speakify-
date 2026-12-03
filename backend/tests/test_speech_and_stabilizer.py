"""Tests for transcript stabilization, Telugu-English code-switching, confidence, and entities."""

from __future__ import annotations

from app.speech.language_utils import (
    analyze_scripts,
    evaluate_language_certainty,
    extract_critical_entities,
)
from app.speech.stabilizer import TranscriptStabilizer
from app.speech.transcriber import _collapse_repetition_loops, calibrate_confidence


def test_collapse_repetition_loops() -> None:
    text, looped = _collapse_repetition_loops("The demo is on Friday వార్లిలిలిలిలిలిలిలిలి")
    assert looped is True
    assert len(text) < 40

    phrase_text, phrase_looped = _collapse_repetition_loops("వారం వారం వారం వారం వారం వారం")
    assert phrase_looped is True
    assert phrase_text == "వారం"


def test_transcript_stabilizer_deduplicates_overlap() -> None:
    stab = TranscriptStabilizer()
    r1 = stab.commit_final("The demo is on Friday afternoon.")
    assert not r1.is_duplicate
    assert r1.emitted_text == "The demo is on Friday afternoon."

    # Overlapping buffer repeats "on Friday afternoon"
    r2 = stab.commit_final("on Friday afternoon please send the backend API.")
    assert not r2.is_duplicate
    assert r2.overlap_tokens_trimmed >= 3
    assert r2.emitted_text == "please send the backend API."

    # Exact repeat rejected
    r3 = stab.commit_final("please send the backend API.")
    assert r3.is_duplicate


def test_telugu_english_code_switch_detection() -> None:
    mixed = "The demo is on Friday. వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను."
    info = analyze_scripts(mixed)
    assert info["code_switched"] is True
    assert "en" in info["scripts"]
    assert "te" in info["scripts"]

    lang, conf, uncertain, code_switched, unexp = evaluate_language_certainty(
        mixed, detected_lang="te", model_prob=0.88, requested_lang="auto"
    )
    assert lang == "te"
    assert code_switched is True
    assert uncertain is False
    assert unexp["unexpected_script"] is False


def test_language_mismatch_flags_uncertainty() -> None:
    telugu_only = "వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను."
    lang, _, uncertain, _, _ = evaluate_language_certainty(
        telugu_only, detected_lang="en", model_prob=0.72, requested_lang="auto"
    )
    assert uncertain is True
    assert lang == "te"


def test_critical_entity_extraction() -> None:
    text = "Tejas, call +91 9876543210 by Thursday evening at 5:30 PM regarding 250 units."
    words = [{"word": "Tejas,", "probability": 0.92}, {"word": "250", "probability": 0.42}]
    entities = extract_critical_entities(text, words, segment_confidence=0.72)
    types = {e["entity_type"] for e in entities}
    assert "phone" in types
    assert "deadline" in types
    assert "time" in types
    assert "low_confidence" in types


def test_confidence_calibration_penalizes_noise() -> None:
    clean = calibrate_confidence(-0.15, snr_db=22.0, no_speech_prob=0.02)
    noisy = calibrate_confidence(-0.15, snr_db=2.0, no_speech_prob=0.65)
    assert clean > noisy
    assert 0.0 <= noisy <= 1.0
