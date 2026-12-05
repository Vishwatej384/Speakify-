"""Unified Multilingual Speech Recognizer delegating cleanly to BaseASRBackend adapters."""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from dataclasses import asdict, dataclass, field

import numpy as np

from app.config import HardwareProfile, detect_hardware, get_settings
from app.speech.backends import (
    MLX_MODEL_MAP,  # noqa: F401
    BaseASRBackend,
    FasterWhisperBackend,
    MLXWhisperBackend,
    RawASRDecode,
    WhisperCppBackend,
)
from app.speech.language_utils import (
    LanguageHysteresisTracker,
    evaluate_language_certainty,
    extract_critical_entities,
    is_silence_hallucination,
)

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionResult:
    """Output of transcribing one audio segment with calibrated uncertainty & language diagnostics."""

    text: str
    language: str
    language_confidence: float
    language_uncertain: bool
    code_switched: bool
    confidence: float
    words: list[dict]
    entities: list[dict]
    inference_ms: float
    backend_used: str
    model_used: str
    unexpected_script: bool = False
    unexpected_scripts_found: list[str] = field(default_factory=list)
    silence_hallucination_filtered: bool = False
    fallback_triggered: bool = False
    language_diagnostics: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _collapse_repetition_loops(text: str) -> tuple[str, bool]:
    """Collapse pathological Whisper decoder word or character/syllable repetition loops."""
    loop_found = False
    collapsed_chars, char_subs = re.subn(r"([^\s]{1,4})\1{3,}", r"\1", text)
    if char_subs > 0:
        text = collapsed_chars
        loop_found = True

    tokens = text.split()
    if len(tokens) < 6:
        return text, loop_found
    for n in (1, 2):
        i = 0
        out: list[str] = []
        ngram_loop = False
        while i < len(tokens):
            gram = tokens[i : i + n]
            count = 1
            while (
                i + (count + 1) * n <= len(tokens)
                and tokens[i + count * n : i + (count + 1) * n] == gram
            ):
                count += 1
            if count >= 4:
                out.extend(gram)
                i += count * n
                ngram_loop = True
            else:
                out.append(tokens[i])
                i += 1
        if ngram_loop:
            return " ".join(out), True
        tokens = out
    return text, loop_found


def calibrate_confidence(avg_logprob: float, snr_db: float, no_speech_prob: float) -> float:
    """Combine Whisper acoustic log-probability, no-speech probability, and SNR into [0, 1]."""
    acoustic_prob = math.exp(max(-4.5, min(0.0, avg_logprob)))
    snr_factor = 1.0 if snr_db >= 14.0 else max(0.55, 0.55 + 0.45 * (max(snr_db, 0.0) / 14.0))
    speech_factor = max(0.25, 1.0 - max(0.0, min(1.0, no_speech_prob)))
    calibrated = acoustic_prob * (0.75 + 0.25 * snr_factor) * (0.65 + 0.35 * speech_factor)
    return round(max(0.05, min(0.99, calibrated)), 3)


class WhisperEngine:
    """Thread-safe speech recognizer wrapping unified backends with automatic CPU fallback."""

    def __init__(
        self,
        backend: str | None = None,
        model_size: str | None = None,
        compute_type: str | None = None,
    ) -> None:
        settings = get_settings()
        hw: HardwareProfile = detect_hardware()

        req_backend = backend or settings.asr_backend
        if req_backend == "auto":
            self.backend = hw.recommended_backend
        elif req_backend == "mlx" and not hw.mlx_available:
            logger.warning("MLX requested but unavailable; falling back to faster-whisper CPU.")
            self.backend = "faster-whisper"
        elif req_backend == "whisper.cpp" and not hw.whisper_cpp_available:
            logger.warning("whisper.cpp requested but unavailable; falling back to faster-whisper CPU.")
            self.backend = "faster-whisper"
        else:
            self.backend = req_backend

        self.model_size = model_size or settings.asr_model or hw.recommended_model
        req_compute = compute_type or settings.compute_type
        if req_compute == "auto":
            if self.backend == "mlx" or (self.backend == "faster-whisper" and hw.cuda_available):
                self.compute_type = hw.recommended_compute_type
            else:
                self.compute_type = "int8"
        else:
            self.compute_type = req_compute

        self._lock = threading.Lock()
        self._model_ready = False
        self._last_error: str | None = None
        self._fallback_triggered = False

        self._cpu_fallback_adapter = FasterWhisperBackend(device="cpu", compute_type="int8")
        if self.backend == "mlx":
            self._adapter: BaseASRBackend = MLXWhisperBackend()
        elif self.backend == "whisper.cpp":
            self._adapter = WhisperCppBackend()
        elif hw.cuda_available and req_backend in ("auto", "faster-whisper-cuda", "cuda"):
            self._adapter = FasterWhisperBackend(device="cuda", compute_type=self.compute_type)
        else:
            self._adapter = self._cpu_fallback_adapter

    @property
    def is_loaded(self) -> bool:
        return self._model_ready

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def warm_up(self) -> dict:
        """Eagerly verify/load the active speech backend with silent micro-clip."""
        t0 = time.perf_counter()
        try:
            self._decode_with_fallback(
                np.zeros(3200, dtype=np.float32),
                language="en",
                beam_size=1,
                initial_prompt=None,
                condition_on_previous=False,
            )
            self._model_ready = True
            self._last_error = None
            return {
                "status": "ready",
                "backend": self.backend,
                "model": self.model_size,
                "fallback_triggered": self._fallback_triggered,
                "load_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except Exception as exc:
            self._last_error = str(exc)
            logger.exception("Speech model initialization failed")
            return {
                "status": "error",
                "backend": self.backend,
                "model": self.model_size,
                "error": str(exc),
            }

    def _decode_with_fallback(
        self,
        audio: np.ndarray,
        *,
        language: str | None,
        beam_size: int,
        initial_prompt: str | None,
        condition_on_previous: bool,
    ) -> RawASRDecode:
        try:
            res = self._adapter.decode(
                audio,
                model_size=self.model_size,
                language=language,
                beam_size=beam_size,
                initial_prompt=initial_prompt,
                condition_on_previous=condition_on_previous,
            )
            self._model_ready = True
            if res.fallback_triggered:
                self._fallback_triggered = True
                self.backend = res.backend_id
            return res
        except Exception as exc:
            if self._adapter is not self._cpu_fallback_adapter:
                logger.warning(
                    "Backend '%s' failed (%s); falling back seamlessly to faster-whisper CPU int8.",
                    self._adapter.backend_id,
                    exc,
                )
                self._adapter = self._cpu_fallback_adapter
                self.backend = "faster-whisper"
                self.compute_type = "int8"
                self._fallback_triggered = True
                res = self._cpu_fallback_adapter.decode(
                    audio,
                    model_size=self.model_size,
                    language=language,
                    beam_size=beam_size,
                    initial_prompt=initial_prompt,
                    condition_on_previous=condition_on_previous,
                )
                res.fallback_triggered = True
                self._model_ready = True
                return res
            raise

    def detect_language_distribution(self, audio: np.ndarray) -> dict[str, float] | None:
        """Return model-level probability distribution across Whisper languages."""
        if audio.size < 3200:
            return None
        probs = self._adapter.detect_languages(audio, self.model_size)
        if probs is not None:
            self._model_ready = True
        return probs

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        language: str = "en",
        constraint_mode: str = "single",
        expected_languages: list[str] | None = None,
        primary_language: str | None = None,
        hysteresis: LanguageHysteresisTracker | None = None,
        beam_size: int = 2,
        initial_prompt: str | None = None,
        snr_db: float = 18.0,
        speech_frame_ratio: float = 1.0,
        rms: float = 0.05,
    ) -> TranscriptionResult:
        """Transcribe 16kHz mono float32 audio with language constraints and script guards.

        Always uses task="transcribe" (never translates).
        """
        eff_primary = primary_language or ("en" if language == "auto" else language)
        eff_expected = expected_languages or (
            ["en"] if language == "auto" and constraint_mode != "unrestricted" else [eff_primary]
        )

        if language == "auto" and expected_languages is None and constraint_mode == "single":
            eff_mode = "unrestricted"
        else:
            eff_mode = constraint_mode

        if audio.size < 1600:
            return TranscriptionResult(
                text="",
                language=eff_primary,
                language_confidence=0.0,
                language_uncertain=False,
                code_switched=False,
                confidence=0.0,
                words=[],
                entities=[],
                inference_ms=0.0,
                backend_used=self.backend,
                model_used=self.model_size,
            )

        t0 = time.perf_counter()
        lang_diag: dict = {"mode": eff_mode}

        if eff_mode == "single":
            lang_arg: str | None = eff_primary
            lang_diag = {"mode": "single", "selected": eff_primary}
        elif eff_mode == "constrained_multi":
            tracker = hysteresis or LanguageHysteresisTracker(
                constraint_mode="constrained_multi",
                expected_languages=eff_expected,
                primary_language=eff_primary,
            )
            probs = self.detect_language_distribution(audio)
            lang_arg, lang_diag = tracker.select_decoding_language(
                probs, snr_db=snr_db, rms=rms
            )
        else:
            lang_arg = None
            lang_diag = {"mode": "unrestricted", "selected": None}

        result = self._build_result(
            audio,
            lang_arg=lang_arg,
            requested_lang=eff_primary if eff_mode != "unrestricted" else "auto",
            expected_languages=eff_expected,
            constraint_mode=eff_mode,
            beam_size=beam_size,
            initial_prompt=initial_prompt,
            snr_db=snr_db,
            speech_frame_ratio=speech_frame_ratio,
            rms=rms,
            t0=t0,
        )
        result.language_diagnostics = lang_diag

        if result.unexpected_script and not result.silence_hallucination_filtered and eff_mode != "unrestricted":
            logger.warning(
                "Unexpected script(s) %s detected; retrying constrained to primary='%s'.",
                result.unexpected_scripts_found,
                eff_primary,
            )
            retry = self._build_result(
                audio,
                lang_arg=eff_primary,
                requested_lang=eff_primary,
                expected_languages=eff_expected,
                constraint_mode="single",
                beam_size=max(2, beam_size),
                initial_prompt=initial_prompt,
                snr_db=snr_db,
                speech_frame_ratio=speech_frame_ratio,
                rms=rms,
                t0=t0,
            )
            retry.language_diagnostics = {
                **lang_diag,
                "unexpected_script_recovered": not retry.unexpected_script,
                "original_unexpected_scripts": result.unexpected_scripts_found,
            }
            if retry.text and not retry.unexpected_script:
                return retry
            result.confidence = round(min(result.confidence, 0.35), 3)

        return result

    def _build_result(
        self,
        audio: np.ndarray,
        *,
        lang_arg: str | None,
        requested_lang: str,
        expected_languages: list[str],
        constraint_mode: str,
        beam_size: int,
        initial_prompt: str | None,
        snr_db: float,
        speech_frame_ratio: float,
        rms: float,
        t0: float,
    ) -> TranscriptionResult:
        raw = self._decode_with_fallback(
            audio,
            language=lang_arg,
            beam_size=beam_size,
            initial_prompt=initial_prompt,
            condition_on_previous=(constraint_mode == "single"),
        )
        full_text, had_loop = _collapse_repetition_loops(raw.text)

        if is_silence_hallucination(
            full_text,
            speech_frame_ratio=speech_frame_ratio,
            rms=rms,
            avg_logprob=raw.avg_logprob,
            no_speech_prob=raw.no_speech_prob,
        ):
            return TranscriptionResult(
                text="",
                language=lang_arg or "en",
                language_confidence=0.0,
                language_uncertain=False,
                code_switched=False,
                confidence=0.0,
                words=[],
                entities=[],
                inference_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                backend_used=raw.backend_id,
                model_used=raw.model_id,
                silence_hallucination_filtered=True,
                fallback_triggered=raw.fallback_triggered,
            )

        confidence = calibrate_confidence(raw.avg_logprob, snr_db, raw.no_speech_prob)
        if had_loop:
            confidence = round(min(confidence, 0.45), 3)

        resolved_lang, lang_conf, lang_uncertain, code_switched, unexp = evaluate_language_certainty(
            full_text,
            raw.detected_language,
            raw.language_probability,
            requested_lang,
            expected_languages=expected_languages,
            constraint_mode=constraint_mode,
        )
        entities = extract_critical_entities(full_text, raw.words, confidence)
        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return TranscriptionResult(
            text=full_text,
            language=resolved_lang,
            language_confidence=lang_conf,
            language_uncertain=lang_uncertain,
            code_switched=code_switched,
            confidence=confidence,
            words=raw.words,
            entities=entities,
            inference_ms=inference_ms,
            backend_used=raw.backend_id,
            model_used=raw.model_id,
            unexpected_script=bool(unexp["unexpected"]),
            unexpected_scripts_found=list(unexp["unexpected_scripts"]),
            fallback_triggered=raw.fallback_triggered,
        )


_shared_engine: WhisperEngine | None = None
_shared_lock = threading.Lock()


def get_shared_whisper_engine() -> WhisperEngine:
    """Return a singleton WhisperEngine so loaded model weights are reused across sessions."""
    global _shared_engine
    if _shared_engine is None:
        with _shared_lock:
            if _shared_engine is None:
                _shared_engine = WhisperEngine()
    return _shared_engine
