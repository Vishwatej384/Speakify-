"""Hybrid Adaptive Speech Inference Engine — Speakify's signature engineering system.

Supports three user-facing modes plus an internal benchmark baseline:
- `fast` (Fast): Short low-latency windows, rapid preliminary partials, beam=1
- `balanced` (Balanced, alias `adaptive`): Dynamic pause-aligned segmentation +
  queue/CPU/SNR adaptation + selective higher-quality reprocessing
- `precision` (Precision, alias `accuracy`): Extended VAD-endpointed windows + beam=4 + reprocessing
- `fixed`: Internal 2.0s fixed-window baseline for reproducible research benchmarking

Integrates constrained multilingual language identification with hysteresis,
silence-hallucination suppression, and unexpected-script recovery.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Literal

import numpy as np
import psutil

from app.audio.preprocessing import SAMPLE_RATE, AudioMetrics, AudioPreprocessor
from app.speech.language_utils import LanguageHysteresisTracker, extract_critical_entities
from app.speech.stabilizer import TranscriptStabilizer
from app.speech.transcriber import TranscriptionResult, WhisperEngine

InferenceMode = Literal["fixed", "fast", "balanced", "precision", "adaptive", "accuracy"]


def normalize_inference_mode(mode: str) -> Literal["fixed", "fast", "balanced", "precision"]:
    """Map legacy ('adaptive', 'accuracy') and V2 mode names consistently."""
    mapping = {
        "adaptive": "balanced",
        "balanced": "balanced",
        "accuracy": "precision",
        "precision": "precision",
        "fast": "fast",
        "fixed": "fixed",
    }
    return mapping.get(mode, "balanced")  # type: ignore[return-value]


@dataclass
class EngineTelemetry:
    """Real-time diagnostic telemetry emitted by the Hybrid Inference Engine."""

    mode: str
    target_window_sec: float
    current_buffer_sec: float
    queue_depth: int
    cpu_percent: float
    ram_percent: float
    snr_db: float
    last_preprocessing_ms: float
    last_inference_ms: float
    last_e2e_latency_ms: float
    last_confidence: float
    active_language: str
    reprocess_count: int
    partial_count: int
    final_count: int
    hallucinations_filtered: int
    strategy_reason: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class EmittedCaption:
    """Caption event produced by the engine for WebSocket broadcasting & storage."""

    text: str
    is_final: bool
    start_time: float
    end_time: float
    language: str
    language_confidence: float
    language_uncertain: bool
    code_switched: bool
    confidence: float
    words: list[dict]
    entities: list[dict]
    inference_mode: str
    preprocessing_ms: float
    inference_ms: float
    e2e_latency_ms: float
    snr_db: float
    overlapping_speech: bool
    reprocessed: bool
    audio_segment: np.ndarray
    unexpected_script: bool = False
    unexpected_scripts_found: list[str] = field(default_factory=list)


class AdaptiveInferenceEngine:
    """Hybrid audio segmentation, constrained language hysteresis, reprocessing, and stabilization."""

    def __init__(
        self,
        whisper: WhisperEngine,
        preprocessor: AudioPreprocessor,
        *,
        mode: InferenceMode = "balanced",
        language: str = "en",
        constraint_mode: str = "single",
        expected_languages: list[str] | None = None,
        primary_language: str | None = None,
        noise_suppression: bool = True,
        vocabulary_prompt: str | None = None,
        precision_whisper: WhisperEngine | None = None,
    ) -> None:
        self.whisper = whisper
        self.precision_whisper = precision_whisper
        self.preprocessor = preprocessor
        self.stabilizer = TranscriptStabilizer()

        self.mode = normalize_inference_mode(mode)
        self.language: str = language
        self.noise_suppression: bool = noise_suppression
        self.vocabulary_prompt: str | None = vocabulary_prompt

        eff_primary = primary_language or ("en" if language == "auto" else language)
        eff_expected = expected_languages or [eff_primary]
        if language == "auto" and expected_languages is None and constraint_mode == "single":
            eff_constraint = "unrestricted"
        else:
            eff_constraint = constraint_mode

        self.hysteresis = LanguageHysteresisTracker(
            constraint_mode=eff_constraint,
            expected_languages=eff_expected,
            primary_language=eff_primary,
        )

        self._buffer: list[np.ndarray] = []
        self._buffer_samples: int = 0
        self._buffer_speech_chunks: int = 0
        self._buffer_total_chunks: int = 0
        self._buffer_rms_accum: list[float] = []
        self._buffer_start_time: float = 0.0
        self._buffer_first_arrival_monotonic: float = 0.0
        self._silence_samples: int = 0
        self._last_partial_emit_ts: float = 0.0

        self._target_window_sec: float = self._initial_window_for_mode(self.mode)
        self._last_preprocessing_ms: float = 0.0
        self._last_inference_ms: float = 0.0
        self._last_e2e_latency_ms: float = 0.0
        self._last_confidence: float = 0.85
        self._reprocess_count: int = 0
        self._partial_count: int = 0
        self._final_count: int = 0
        self._hallucinations_filtered: int = 0
        self._strategy_reason: str = "Nominal initialization"
        self._recent_context_audio: np.ndarray = np.zeros(0, dtype=np.float32)

    @staticmethod
    def _initial_window_for_mode(mode: str) -> float:
        return {
            "fixed": 2.0,
            "fast": 1.1,
            "balanced": 2.3,
            "precision": 3.5,
        }.get(mode, 2.3)

    def set_mode(self, mode: InferenceMode) -> None:
        self.mode = normalize_inference_mode(mode)
        self._target_window_sec = self._initial_window_for_mode(self.mode)

    def update_language_policy(
        self,
        *,
        language: str | None = None,
        constraint_mode: str | None = None,
        expected_languages: list[str] | None = None,
        primary_language: str | None = None,
    ) -> None:
        if language is not None:
            self.language = language
        self.hysteresis.update_config(
            constraint_mode=constraint_mode,
            expected_languages=expected_languages,
            primary_language=primary_language,
        )

    def _build_initial_prompt(self) -> str | None:
        parts: list[str] = []
        if self.vocabulary_prompt:
            parts.append(self.vocabulary_prompt.strip())
        ctx = self.stabilizer.context_prompt(max_tokens=14)
        if ctx:
            parts.append(ctx)
        combined = ". ".join(p for p in parts if p)
        return combined or None

    def _compute_adaptive_window(
        self, metrics: AudioMetrics, queue_depth: int
    ) -> tuple[float, float, int, str]:
        cpu = psutil.cpu_percent(interval=None)
        if self.mode == "fixed":
            return 2.0, 2.0, 1, "Fixed 2.0s benchmark baseline"
        if self.mode == "fast":
            return 1.1, 1.8, 1, "Fast mode: low-latency 1.1s chunks"
        if self.mode == "precision":
            return 3.5, 5.0, 4, "Precision mode: extended 3.5s VAD-aligned beam=4"

        window = 2.3
        max_window = 3.8
        beam = 2
        reasons: list[str] = []

        if queue_depth >= 12 or cpu > 82.0:
            window = 1.4
            max_window = 2.2
            beam = 1
            reasons.append("reducing window due to queue/CPU pressure")
        elif metrics.snr_db < 8.0:
            window = 3.2
            max_window = 4.6
            beam = 3
            reasons.append("expanding context due to noisy audio (SNR<8dB)")
        elif self._last_confidence < 0.62:
            window = 3.0
            max_window = 4.4
            beam = 3
            reasons.append("expanding context due to low prior confidence")
        elif self._last_inference_ms > 1500.0:
            window = 1.8
            max_window = 2.6
            beam = 1
            reasons.append("tightening beam to keep latency responsive")
        else:
            reasons.append("balanced pause-aligned adaptive window")

        return window, max_window, beam, "; ".join(reasons)

    async def process_chunk(
        self,
        raw_samples: np.ndarray,
        chunk_start_time: float,
        chunk_end_time: float,
        queue_depth: int = 0,
        chunk_received_monotonic: float | None = None,
    ) -> tuple[list[EmittedCaption], AudioMetrics, EngineTelemetry]:
        """Ingest one audio chunk, preprocess, and emit partial/final captions when ready."""
        arrival = chunk_received_monotonic or time.monotonic()
        t_pre0 = time.perf_counter()
        processed, metrics = self.preprocessor.process(
            raw_samples,
            noise_suppression=self.noise_suppression,
        )
        pre_ms = round((time.perf_counter() - t_pre0) * 1000.0, 2)
        self._last_preprocessing_ms = pre_ms

        target_sec, max_sec, beam_size, reason = self._compute_adaptive_window(metrics, queue_depth)
        self._target_window_sec = target_sec
        self._strategy_reason = reason

        if self._buffer_samples == 0:
            self._buffer_start_time = chunk_start_time
            self._buffer_first_arrival_monotonic = arrival

        self._buffer.append(processed)
        self._buffer_samples += len(processed)
        self._buffer_total_chunks += 1
        if metrics.is_speech:
            self._buffer_speech_chunks += 1
            self._silence_samples = 0
        else:
            self._silence_samples += len(processed)
        self._buffer_rms_accum.append(metrics.rms)

        buffer_sec = self._buffer_samples / SAMPLE_RATE
        silence_sec = self._silence_samples / SAMPLE_RATE
        emitted: list[EmittedCaption] = []

        should_finalize = False
        if self.mode == "fixed":
            should_finalize = buffer_sec >= 2.0
        else:
            min_speech_flush = 0.7 if self.mode == "fast" else 0.95
            if buffer_sec >= max_sec:
                should_finalize = True
            elif buffer_sec >= target_sec and (not metrics.is_speech or metrics.rms < 0.025):
                should_finalize = True
            elif buffer_sec >= min_speech_flush and silence_sec >= 0.45:
                should_finalize = True

        now = time.monotonic()
        speech_ratio = self._buffer_speech_chunks / max(1, self._buffer_total_chunks)
        mean_rms = float(np.mean(self._buffer_rms_accum)) if self._buffer_rms_accum else metrics.rms

        if (
            not should_finalize
            and self.mode != "fixed"
            and self._last_inference_ms < 1200.0
            and buffer_sec >= 0.9
            and (now - self._last_partial_emit_ts) >= 0.8
            and metrics.is_speech
        ):
            self._last_partial_emit_ts = now
            partial_audio = np.concatenate(self._buffer)
            res = await asyncio.to_thread(
                self.whisper.transcribe,
                partial_audio,
                language=self.language,
                constraint_mode=self.hysteresis.constraint_mode,
                expected_languages=self.hysteresis.expected_languages,
                primary_language=self.hysteresis.primary_language,
                hysteresis=self.hysteresis,
                beam_size=1,
                initial_prompt=self._build_initial_prompt(),
                snr_db=metrics.snr_db,
                speech_frame_ratio=speech_ratio,
                rms=mean_rms,
            )
            if res.silence_hallucination_filtered:
                self._hallucinations_filtered += 1
            partial_text = self.stabilizer.stabilize_partial(res.text)
            if partial_text:
                self._partial_count += 1
                self._last_inference_ms = res.inference_ms
                e2e_ms = round((time.monotonic() - self._buffer_first_arrival_monotonic) * 1000.0, 2)
                self._last_e2e_latency_ms = e2e_ms
                emitted.append(
                    EmittedCaption(
                        text=partial_text,
                        is_final=False,
                        start_time=self._buffer_start_time,
                        end_time=chunk_end_time,
                        language=res.language,
                        language_confidence=res.language_confidence,
                        language_uncertain=res.language_uncertain,
                        code_switched=res.code_switched,
                        confidence=res.confidence,
                        words=res.words,
                        entities=res.entities,
                        inference_mode=self.mode,
                        preprocessing_ms=pre_ms,
                        inference_ms=res.inference_ms,
                        e2e_latency_ms=e2e_ms,
                        snr_db=metrics.snr_db,
                        overlapping_speech=metrics.overlapping_speech,
                        reprocessed=False,
                        audio_segment=partial_audio,
                        unexpected_script=res.unexpected_script,
                        unexpected_scripts_found=res.unexpected_scripts_found,
                    )
                )

        if should_finalize:
            cap = await self._finalize_buffer(
                end_time=chunk_end_time,
                beam_size=beam_size,
                metrics=metrics,
                queue_depth=queue_depth,
                preprocessing_ms=pre_ms,
            )
            if cap is not None:
                emitted.append(cap)

        telemetry = self.get_telemetry(queue_depth=queue_depth, snr_db=metrics.snr_db)
        return emitted, metrics, telemetry

    async def flush(self, end_time: float) -> EmittedCaption | None:
        """Flush any remaining buffered audio at pause/stop."""
        if self._buffer_samples < int(0.35 * SAMPLE_RATE):
            self._reset_buffer()
            return None
        audio = np.concatenate(self._buffer)
        t_pre0 = time.perf_counter()
        _, metrics = self.preprocessor.process(audio, noise_suppression=False, normalize=False)
        pre_ms = round((time.perf_counter() - t_pre0) * 1000.0, 2)
        return await self._finalize_buffer(
            end_time=end_time,
            beam_size=2,
            metrics=metrics,
            queue_depth=0,
            preprocessing_ms=pre_ms,
        )

    @staticmethod
    def _extract_new_words_after_context(
        words: list[dict], context_sec: float, fallback_text: str
    ) -> str:
        if not words:
            return fallback_text
        kept = [
            str(w.get("word", ""))
            for w in words
            if float(w.get("end", 0.0)) > max(0.0, context_sec - 0.12)
        ]
        joined = "".join(kept).strip()
        return joined if joined else fallback_text

    async def _finalize_buffer(
        self,
        *,
        end_time: float,
        beam_size: int,
        metrics: AudioMetrics,
        queue_depth: int,
        preprocessing_ms: float,
    ) -> EmittedCaption | None:
        segment_audio = np.concatenate(self._buffer)
        start_time = self._buffer_start_time
        first_arrival = self._buffer_first_arrival_monotonic or time.monotonic()
        speech_ratio = self._buffer_speech_chunks / max(1, self._buffer_total_chunks)
        mean_rms = float(np.mean(self._buffer_rms_accum)) if self._buffer_rms_accum else metrics.rms
        self._reset_buffer()

        seg_prob = self.preprocessor.vad.speech_probability(segment_audio, SAMPLE_RATE)
        if seg_prob < 0.22 and float(np.sqrt(np.mean(segment_audio**2) + 1e-12)) < 0.008:
            return None

        prompt = self._build_initial_prompt()
        active_asr = (
            self.precision_whisper
            if (self.mode == "precision" and self.precision_whisper is not None)
            else self.whisper
        )

        res: TranscriptionResult = await asyncio.to_thread(
            active_asr.transcribe,
            segment_audio,
            language=self.language,
            constraint_mode=self.hysteresis.constraint_mode,
            expected_languages=self.hysteresis.expected_languages,
            primary_language=self.hysteresis.primary_language,
            hysteresis=self.hysteresis,
            beam_size=beam_size,
            initial_prompt=prompt,
            snr_db=metrics.snr_db,
            speech_frame_ratio=speech_ratio,
            rms=mean_rms,
        )
        if res.silence_hallucination_filtered:
            self._hallucinations_filtered += 1
            return None

        total_inference_ms = res.inference_ms
        reprocessed = False

        if (
            self.mode in ("balanced", "precision")
            and res.text
            and (
                res.confidence < 0.62
                or res.unexpected_script
                or any(e.get("needs_confirmation") for e in res.entities)
            )
            and queue_depth < 10
            and self._recent_context_audio.size >= int(0.5 * SAMPLE_RATE)
        ):
            ctx_tail = self._recent_context_audio[-int(0.8 * SAMPLE_RATE) :]
            ctx_dur_sec = len(ctx_tail) / SAMPLE_RATE
            combined = np.concatenate([ctx_tail, segment_audio])
            re_res = await asyncio.to_thread(
                active_asr.transcribe,
                combined,
                language=self.language,
                constraint_mode=self.hysteresis.constraint_mode,
                expected_languages=self.hysteresis.expected_languages,
                primary_language=self.hysteresis.primary_language,
                hysteresis=self.hysteresis,
                beam_size=max(3, beam_size + 1),
                initial_prompt=prompt,
                snr_db=metrics.snr_db,
                speech_frame_ratio=max(0.25, speech_ratio),
                rms=mean_rms,
            )
            total_inference_ms += re_res.inference_ms
            if re_res.text and not re_res.unexpected_script and re_res.confidence > res.confidence + 0.05:
                stripped = self._extract_new_words_after_context(
                    re_res.words, ctx_dur_sec, re_res.text
                )
                re_res.text = stripped
                re_res.entities = extract_critical_entities(
                    stripped, re_res.words, re_res.confidence
                )
                res = re_res
                reprocessed = True
                self._reprocess_count += 1

        self._recent_context_audio = segment_audio[-SAMPLE_RATE:].copy()

        stab = self.stabilizer.commit_final(res.text)
        self._last_inference_ms = round(total_inference_ms, 2)
        if stab.is_duplicate or not stab.emitted_text:
            return None

        self._final_count += 1
        self._last_confidence = res.confidence
        e2e_ms = round((time.monotonic() - first_arrival) * 1000.0, 2)
        self._last_e2e_latency_ms = e2e_ms

        return EmittedCaption(
            text=stab.emitted_text,
            is_final=True,
            start_time=start_time,
            end_time=end_time,
            language=res.language,
            language_confidence=res.language_confidence,
            language_uncertain=res.language_uncertain,
            code_switched=res.code_switched,
            confidence=res.confidence,
            words=res.words,
            entities=res.entities,
            inference_mode=self.mode,
            preprocessing_ms=preprocessing_ms,
            inference_ms=round(total_inference_ms, 2),
            e2e_latency_ms=e2e_ms,
            snr_db=metrics.snr_db,
            overlapping_speech=metrics.overlapping_speech,
            reprocessed=reprocessed,
            audio_segment=segment_audio,
            unexpected_script=res.unexpected_script,
            unexpected_scripts_found=res.unexpected_scripts_found,
        )

    def _reset_buffer(self) -> None:
        self._buffer.clear()
        self._buffer_samples = 0
        self._buffer_speech_chunks = 0
        self._buffer_total_chunks = 0
        self._buffer_rms_accum.clear()
        self._silence_samples = 0
        self._buffer_first_arrival_monotonic = 0.0

    def get_telemetry(self, queue_depth: int = 0, snr_db: float = 0.0) -> EngineTelemetry:
        return EngineTelemetry(
            mode=self.mode,
            target_window_sec=round(self._target_window_sec, 2),
            current_buffer_sec=round(self._buffer_samples / SAMPLE_RATE, 2),
            queue_depth=queue_depth,
            cpu_percent=round(psutil.cpu_percent(interval=None), 1),
            ram_percent=round(psutil.virtual_memory().percent, 1),
            snr_db=round(snr_db, 2),
            last_preprocessing_ms=round(self._last_preprocessing_ms, 1),
            last_inference_ms=round(self._last_inference_ms, 1),
            last_e2e_latency_ms=round(self._last_e2e_latency_ms, 1),
            last_confidence=round(self._last_confidence, 3),
            active_language=self.hysteresis.active_language,
            reprocess_count=self._reprocess_count,
            partial_count=self._partial_count,
            final_count=self._final_count,
            hallucinations_filtered=self._hallucinations_filtered,
            strategy_reason=self._strategy_reason,
        )
