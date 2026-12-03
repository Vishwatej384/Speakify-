"""Phase A regression tests: language constraints, hysteresis, unexpected scripts, silence filtering, hybrid engine, and mic diagnostics."""

from __future__ import annotations

import io
import uuid
import wave

import numpy as np
from fastapi.testclient import TestClient

from app.audio.preprocessing import AudioPreprocessor
from app.speech.adaptive_engine import AdaptiveInferenceEngine, normalize_inference_mode
from app.speech.language_utils import (
    LanguageHysteresisTracker,
    detect_unexpected_scripts,
    evaluate_language_certainty,
    is_silence_hallucination,
)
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


def test_unexpected_script_blocks_urdu_on_english_session() -> None:
    urdu_hallucination = "یہ ایک ٹیسٹ ہے شکریہ"
    res = detect_unexpected_scripts(
        urdu_hallucination,
        expected_languages=["en"],
        constraint_mode="single",
    )
    assert res["unexpected"] is True
    assert "arabic_urdu" in res["unexpected_scripts"]

    lang, _, uncertain, _, unexp = evaluate_language_certainty(
        urdu_hallucination,
        detected_lang="ur",
        model_prob=0.68,
        requested_lang="en",
        expected_languages=["en"],
        constraint_mode="single",
    )
    assert lang == "en"
    assert uncertain is True
    assert unexp["unexpected"] is True


def test_telugu_english_allowed_in_constrained_multi_but_urdu_rejected() -> None:
    mixed = "The demo is on Friday. వీడియో నేను గురువారం పంపిస్తాను."
    ok_res = detect_unexpected_scripts(
        mixed, expected_languages=["en", "te"], constraint_mode="constrained_multi"
    )
    assert ok_res["unexpected"] is False

    urdu_leak = "వీడియో నేను السلام عليكم"
    bad_res = detect_unexpected_scripts(
        urdu_leak, expected_languages=["en", "te"], constraint_mode="constrained_multi"
    )
    assert bad_res["unexpected"] is True
    assert "arabic_urdu" in bad_res["unexpected_scripts"]


def test_language_hysteresis_tracker_constrains_and_stabilizes() -> None:
    # Single-language lock never deviates
    single_tracker = LanguageHysteresisTracker(
        constraint_mode="single", expected_languages=["en"], primary_language="en"
    )
    chosen, info = single_tracker.select_decoding_language({"ur": 0.91, "en": 0.05})
    assert chosen == "en"
    assert info["mode"] == "single"

    # Constrained multi rejects unrelated languages and applies hysteresis + Indic prior
    multi_tracker = LanguageHysteresisTracker(
        constraint_mode="constrained_multi",
        expected_languages=["en", "te"],
        primary_language="en",
        hysteresis_margin=0.14,
    )
    # Small jitter doesn't flip away from primary 'en'
    lang1, info1 = multi_tracker.select_decoding_language({"en": 0.45, "te": 0.48, "ur": 0.07})
    assert lang1 == "en"
    assert info1["hysteresis_held"] is True

    # Strong Indic family mass (e.g. hi+te split when P(en) < 0.12) switches cleanly to 'te'
    lang2, info2 = multi_tracker.select_decoding_language(
        {"en": 0.04, "hi": 0.34, "ta": 0.12, "te": 0.28, "ur": 0.22}
    )
    assert lang2 == "te"
    assert info2["switched"] is True


def test_silence_hallucination_filter() -> None:
    assert (
        is_silence_hallucination(
            "Thanks for watching.",
            speech_frame_ratio=0.12,
            rms=0.005,
            avg_logprob=-0.8,
            no_speech_prob=0.62,
        )
        is True
    )
    assert (
        is_silence_hallucination(
            "...",
            speech_frame_ratio=0.9,
            rms=0.05,
            avg_logprob=-0.2,
            no_speech_prob=0.1,
        )
        is True
    )
    assert (
        is_silence_hallucination(
            "We need to deploy the backend service tomorrow.",
            speech_frame_ratio=0.75,
            rms=0.045,
            avg_logprob=-0.22,
            no_speech_prob=0.04,
        )
        is False
    )


def test_hybrid_engine_modes_and_normalization() -> None:
    assert normalize_inference_mode("adaptive") == "balanced"
    assert normalize_inference_mode("accuracy") == "precision"
    assert normalize_inference_mode("fast") == "fast"
    assert normalize_inference_mode("fixed") == "fixed"

    whisper = WhisperEngine(backend="faster_whisper", model_size="tiny")
    pre = AudioPreprocessor()
    fast_engine = AdaptiveInferenceEngine(
        whisper, pre, mode="fast", constraint_mode="single", expected_languages=["en"], primary_language="en"
    )
    balanced_engine = AdaptiveInferenceEngine(
        whisper, pre, mode="balanced", constraint_mode="constrained_multi", expected_languages=["en", "te"], primary_language="en"
    )
    precision_engine = AdaptiveInferenceEngine(
        whisper, pre, mode="precision", constraint_mode="single", expected_languages=["te"], primary_language="te"
    )

    assert fast_engine.mode == "fast"
    assert balanced_engine.mode == "balanced"
    assert precision_engine.mode == "precision"
    assert (
        fast_engine._target_window_sec
        <= balanced_engine._target_window_sec
        <= precision_engine._target_window_sec
    )


def test_new_user_defaults_to_english_balanced_and_translation_off(client: TestClient) -> None:
    uid = uuid.uuid4().hex[:8]
    resp = client.post(
        "/api/auth/signup",
        json={
            "email": f"v2_{uid}@speakify.local",
            "username": f"v2user_{uid}",
            "password": "StrongPassword123!",
            "full_name": "V2 Test User",
        },
    )
    assert resp.status_code == 201
    user = resp.json()["user"]
    assert user["preferred_language"] == "en"
    assert user["default_mode"] == "balanced"

    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}
    sess_resp = client.post("/api/sessions", headers=headers, json={"title": "Default Session"})
    assert sess_resp.status_code == 201
    sess = sess_resp.json()["session"]
    assert sess["language_mode"] == "en"
    assert sess["language_constraint_mode"] == "single"
    assert sess["expected_languages"] == ["en"]
    assert sess["primary_language"] == "en"
    assert sess["inference_mode"] == "balanced"
    assert sess["translation_target"] is None


def test_pre_session_mic_diagnostics_endpoint(client: TestClient) -> None:
    uid = uuid.uuid4().hex[:8]
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": f"diag_{uid}@speakify.local",
            "username": f"diaguser_{uid}",
            "password": "StrongPassword123!",
            "full_name": "Diagnostics User",
        },
    )
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    # Generate 1.2s very quiet sine tone -> verifies genuine RMS dBFS and quiet warning
    t = np.linspace(0.0, 1.2, int(1.2 * 16000), endpoint=False)
    quiet_audio = (0.002 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32)
    wav_bytes = _make_wav_bytes(quiet_audio)

    diag_resp = client.post(
        "/api/audio/test-transcribe",
        headers=headers,
        files={"file": ("mic_check.wav", wav_bytes, "audio/wav")},
        data={
            "language": "en",
            "constraint_mode": "single",
            "expected_languages": '["en"]',
            "primary_language": "en",
            "noise_suppression": "true",
        },
    )
    assert diag_resp.status_code == 200
    payload = diag_resp.json()
    assert payload["diagnostics"]["duration_sec"] == 1.2
    assert payload["diagnostics"]["rms_dbfs"] < -40.0
    assert len(payload["diagnostics"]["warnings"]) >= 1
    assert payload["transcription"]["language"] == "en"
    assert payload["transcription"]["unexpected_script"] is False
