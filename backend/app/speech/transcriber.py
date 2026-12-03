"""Multilingual local speech recognition engine supporting MLX-Whisper and Faster-Whisper.

Features:
- Hardware-aware routing (Apple Silicon MLX Metal GPU vs. Faster-Whisper CPU/CUDA)
- Constrained multilingual language identification using model SOT probabilities + hysteresis
- Unexpected-script detection (flags/recovers Urdu/Arabic/foreign script hallucinations)
- Silence hallucination filtering & pathological repetition-loop suppression
- Always uses task="transcribe" (never silently translates)
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from dataclasses import asdict, dataclass, field

import numpy as np

from app.config import HardwareProfile, detect_hardware, get_settings
from app.speech.language_utils import (
    LanguageHysteresisTracker,
    detect_unexpected_scripts,
    evaluate_language_certainty,
    extract_critical_entities,
    is_silence_hallucination,
)

logger = logging.getLogger(__name__)

MLX_MODEL_MAP = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3-turbo-q4": "mlx-community/whisper-large-v3-turbo-q4",
}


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
    """Thread-safe multilingual speech recognizer with constrained language identification."""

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
            logger.warning(
                "MLX requested but unavailable in this runtime; falling back to faster-whisper."
            )
            self.backend = "faster-whisper"
        else:
            self.backend = req_backend

        self.model_size = model_size or settings.asr_model or hw.recommended_model
        req_compute = compute_type or settings.compute_type
        if req_compute == "auto":
            if self.backend == "mlx" or hw.cuda_available:
                self.compute_type = "float16"
            else:
                self.compute_type = "int8"
        else:
            self.compute_type = req_compute

        self._lock = threading.Lock()
        self._fw_model = None
        self._model_ready = False
        self._last_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model_ready

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def _ensure_faster_whisper(self) -> None:
        if self._fw_model is not None:
            return
        with self._lock:
            if self._fw_model is not None:
                return
            from faster_whisper import WhisperModel

            device = "cuda" if detect_hardware().cuda_available else "cpu"
            fw_model_name = (
                "large-v3-turbo"
                if self.model_size == "large-v3-turbo-q4"
                else self.model_size
            )
            logger.info(
                "Loading faster-whisper model=%s device=%s compute_type=%s",
                fw_model_name,
                device,
                self.compute_type,
            )
            self._fw_model = WhisperModel(
                fw_model_name,
                device=device,
                compute_type=self.compute_type,
                cpu_threads=min(8, detect_hardware().cpu_cores_logical),
            )
            self._model_ready = True

    def warm_up(self) -> dict:
        """Eagerly load the speech recognition model and return status."""
        t0 = time.perf_counter()
        try:
            if self.backend == "faster-whisper":
                self._ensure_faster_whisper()
            else:
                import mlx_whisper

                repo = MLX_MODEL_MAP.get(
                    self.model_size, f"mlx-community/whisper-{self.model_size}-mlx"
                )
                with self._lock:
                    mlx_whisper.transcribe(
                        np.zeros(3200, dtype=np.float32),
                        path_or_hf_repo=repo,
                        task="transcribe",
                        language="en",
                        condition_on_previous_text=False,
                    )
                self._model_ready = True
            self._last_error = None
            return {
                "status": "ready",
                "backend": self.backend,
                "model": self.model_size,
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

    def detect_language_distribution(self, audio: np.ndarray) -> dict[str, float] | None:
        """Return model-level probability distribution across Whisper languages for an audio buffer."""
        if audio.size < 3200:
            return None
        try:
            if self.backend == "faster-whisper":
                self._ensure_faster_whisper()
                assert self._fw_model is not None
                _, _, all_probs = self._fw_model.detect_language(audio=audio.astype(np.float32))
                return {str(code): float(prob) for code, prob in all_probs}

            import mlx.core as mx
            from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
            from mlx_whisper.decoding import detect_language as mlx_detect_language
            from mlx_whisper.transcribe import ModelHolder

            repo = MLX_MODEL_MAP.get(
                self.model_size, f"mlx-community/whisper-{self.model_size}-mlx"
            )
            with self._lock:
                model = ModelHolder.get_model(repo, mx.float16)
                mel = log_mel_spectrogram(
                    audio.astype(np.float32), n_mels=model.dims.n_mels, padding=N_SAMPLES
                )
                mel_seg = pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16)
                _, probs_dict = mlx_detect_language(model, mel_seg)
                self._model_ready = True
            return {str(k): float(v) for k, v in probs_dict.items()}
        except Exception as exc:
            logger.debug("Language distribution probe failed (%s); falling back.", exc)
            return None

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

        # Backwards-compatible handling if caller passes language="auto" without explicit constraint_mode
        if language == "auto" and expected_languages is None and constraint_mode == "single":
            eff_mode = "unrestricted"
        else:
            eff_mode = constraint_mode

        if audio.size < 1600:  # < 0.1s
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

        result = self._run_decode(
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

        # Unexpected-script recovery: if Whisper emitted Urdu/Arabic/Cyrillic/etc. outside allowed scripts,
        # re-decode strictly constrained to primary_language!
        if result.unexpected_script and not result.silence_hallucination_filtered and eff_mode != "unrestricted":
            logger.warning(
                "Unexpected script(s) %s detected; retrying constrained to primary='%s'.",
                result.unexpected_scripts_found,
                eff_primary,
            )
            retry = self._run_decode(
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
            # If even constrained decoding still shows unexpected script, reject or mark strongly uncertain
            result.confidence = round(min(result.confidence, 0.35), 3)

        return result

    def _run_decode(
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
        if self.backend == "mlx":
            return self._transcribe_mlx(
                audio,
                lang_arg=lang_arg,
                requested_lang=requested_lang,
                expected_languages=expected_languages,
                constraint_mode=constraint_mode,
                initial_prompt=initial_prompt,
                snr_db=snr_db,
                speech_frame_ratio=speech_frame_ratio,
                rms=rms,
                t0=t0,
            )
        return self._transcribe_faster_whisper(
            audio,
            lang_arg=lang_arg,
            requested_lang=requested_lang,
            expected_languages=expected_languages,
            constraint_mode=constraint_mode,
            beam_size=beam_size,
            initial_prompt=initial_prompt,
            snr_db=snr_db,
            speech_frame_ratio=speech_frame_ratio,
            rms=rms,
            t0=t0,
        )

    def _transcribe_faster_whisper(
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
        self._ensure_faster_whisper()
        assert self._fw_model is not None

        segments_iter, info = self._fw_model.transcribe(
            audio.astype(np.float32),
            task="transcribe",
            language=lang_arg,
            beam_size=beam_size,
            word_timestamps=True,
            vad_filter=False,
            condition_on_previous_text=(constraint_mode == "single"),
            compression_ratio_threshold=2.2,
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,
            repetition_penalty=1.1,
            no_repeat_ngram_size=3,
            initial_prompt=initial_prompt,
        )

        texts: list[str] = []
        words_out: list[dict] = []
        logprobs: list[float] = []
        no_speech_probs: list[float] = []

        for seg in segments_iter:
            seg_text = seg.text.strip()
            if seg_text:
                texts.append(seg_text)
            logprobs.append(float(getattr(seg, "avg_logprob", -0.5)))
            no_speech_probs.append(float(getattr(seg, "no_speech_prob", 0.0)))
            if getattr(seg, "words", None):
                for w in seg.words:
                    words_out.append(
                        {
                            "word": w.word,
                            "start": round(float(w.start), 3),
                            "end": round(float(w.end), 3),
                            "probability": round(float(w.probability), 3),
                        }
                    )

        full_text = " ".join(texts).strip()
        full_text, had_loop = _collapse_repetition_loops(full_text)
        mean_logprob = sum(logprobs) / len(logprobs) if logprobs else -1.5
        mean_no_speech = sum(no_speech_probs) / len(no_speech_probs) if no_speech_probs else 0.2

        if is_silence_hallucination(
            full_text,
            speech_frame_ratio=speech_frame_ratio,
            rms=rms,
            avg_logprob=mean_logprob,
            no_speech_prob=mean_no_speech,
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
                backend_used="faster-whisper",
                model_used=self.model_size,
                silence_hallucination_filtered=True,
            )

        confidence = calibrate_confidence(mean_logprob, snr_db, mean_no_speech)
        if had_loop:
            confidence = round(min(confidence, 0.45), 3)

        raw_lang = getattr(info, "language", None) or lang_arg or "en"
        raw_lang_prob = float(getattr(info, "language_probability", 0.7))
        resolved_lang, lang_conf, lang_uncertain, code_switched, unexp = evaluate_language_certainty(
            full_text,
            raw_lang,
            raw_lang_prob,
            requested_lang,
            expected_languages=expected_languages,
            constraint_mode=constraint_mode,
        )
        entities = extract_critical_entities(full_text, words_out, confidence)
        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return TranscriptionResult(
            text=full_text,
            language=resolved_lang,
            language_confidence=lang_conf,
            language_uncertain=lang_uncertain,
            code_switched=code_switched,
            confidence=confidence,
            words=words_out,
            entities=entities,
            inference_ms=inference_ms,
            backend_used="faster-whisper",
            model_used=self.model_size,
            unexpected_script=bool(unexp["unexpected"]),
            unexpected_scripts_found=list(unexp["unexpected_scripts"]),
        )

    def _transcribe_mlx(
        self,
        audio: np.ndarray,
        *,
        lang_arg: str | None,
        requested_lang: str,
        expected_languages: list[str],
        constraint_mode: str,
        initial_prompt: str | None,
        snr_db: float,
        speech_frame_ratio: float,
        rms: float,
        t0: float,
    ) -> TranscriptionResult:
        import mlx_whisper

        repo = MLX_MODEL_MAP.get(self.model_size, f"mlx-community/whisper-{self.model_size}-mlx")
        with self._lock:
            result = mlx_whisper.transcribe(
                audio.astype(np.float32),
                path_or_hf_repo=repo,
                task="transcribe",
                language=lang_arg,
                word_timestamps=True,
                condition_on_previous_text=(constraint_mode == "single"),
                compression_ratio_threshold=2.2,
                logprob_threshold=-1.0,
                no_speech_threshold=0.6,
                initial_prompt=initial_prompt,
            )
            self._model_ready = True

        full_text = str(result.get("text", "")).strip()
        full_text, had_loop = _collapse_repetition_loops(full_text)
        segs = result.get("segments", []) or []
        words_out: list[dict] = []
        logprobs: list[float] = []
        no_speech_probs: list[float] = []

        for seg in segs:
            logprobs.append(float(seg.get("avg_logprob", -0.5)))
            no_speech_probs.append(float(seg.get("no_speech_prob", 0.0)))
            for w in seg.get("words", []) or []:
                words_out.append(
                    {
                        "word": w.get("word", ""),
                        "start": round(float(w.get("start", 0.0)), 3),
                        "end": round(float(w.get("end", 0.0)), 3),
                        "probability": round(float(w.get("probability", 0.7)), 3),
                    }
                )

        mean_logprob = sum(logprobs) / len(logprobs) if logprobs else -0.6
        mean_no_speech = sum(no_speech_probs) / len(no_speech_probs) if no_speech_probs else 0.1

        if is_silence_hallucination(
            full_text,
            speech_frame_ratio=speech_frame_ratio,
            rms=rms,
            avg_logprob=mean_logprob,
            no_speech_prob=mean_no_speech,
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
                backend_used="mlx",
                model_used=self.model_size,
                silence_hallucination_filtered=True,
            )

        confidence = calibrate_confidence(mean_logprob, snr_db, mean_no_speech)
        if had_loop:
            confidence = round(min(confidence, 0.45), 3)
        raw_lang = str(result.get("language", lang_arg or "en"))
        resolved_lang, lang_conf, lang_uncertain, code_switched, unexp = evaluate_language_certainty(
            full_text,
            raw_lang,
            0.88 if lang_arg else (0.82 if full_text else 0.3),
            requested_lang,
            expected_languages=expected_languages,
            constraint_mode=constraint_mode,
        )
        entities = extract_critical_entities(full_text, words_out, confidence)
        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return TranscriptionResult(
            text=full_text,
            language=resolved_lang,
            language_confidence=lang_conf,
            language_uncertain=lang_uncertain,
            code_switched=code_switched,
            confidence=confidence,
            words=words_out,
            entities=entities,
            inference_ms=inference_ms,
            backend_used="mlx",
            model_used=self.model_size,
            unexpected_script=bool(unexp["unexpected"]),
            unexpected_scripts_found=list(unexp["unexpected_scripts"]),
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
