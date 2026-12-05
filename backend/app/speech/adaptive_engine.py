"""Hybrid Two-Pass Adaptive Speech Inference Engine — V3 Universal Accuracy & Runtime Adaptation.

Supports four user-facing modes plus the internal research baseline:
- `fast`: Low-latency preliminary & finalized windows (~2.0s target, beam=1)
- `balanced` (alias `adaptive`): Pause-aligned segmentation (~3.8s target, 0.65s pause EOS,
  queue/CPU/SNR/RTF adaptation, selective overlapping two-pass reprocessing)
- `precision` (alias `accuracy`): Extended context (~5.5s target, beam=4)
- `high_accuracy_recording`: Clause/sentence-level capture (~8.0s–14.0s, 1.1s pause EOS,
  no live partial interruption — ideal for slow CPU laptops, lectures & interviews)
- `fixed`: Internal 2.0s fixed-window baseline for reproducible research benchmarking
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Literal

import numpy as np
import psutil

from app.audio.preprocessing import (
    SAMPLE_RATE,
    AudioMetrics,
    AudioPreprocessor,
    PreprocessingMode,
)
from app.speech.language_utils import LanguageHysteresisTracker, extract_critical_entities
from app.speech.stabilizer import TranscriptStabilizer
from app.speech.transcriber import TranscriptionResult, WhisperEngine

InferenceMode = Literal[
    "fixed",
    "fast",
    "balanced",
    "precision",
    "high_accuracy_recording",
    "adaptive",
    "accuracy",
]


def normalize_inference_mode(
    mode: str,
) -> Literal["fixed", "fast", "balanced", "precision", "high_accuracy_recording"]:
    """Map legacy ('adaptive', 'accuracy') and V3 mode names consistently."""
    mapping = {
        "adaptive": "balanced",
        "balanced": "balanced",
        "accuracy": "precision",
        "precision": "precision",
        "high_accuracy_recording": "high_accuracy_recording",
        "fast": "fast",
        "fixed": "fixed",
    }
    return mapping.get(mode, "balanced")  # type: ignore[return-value]


@dataclass
class EngineTelemetry:
    """Real-time diagnostic telemetry emitted by the Hybrid Inference Engine."""

    mode: str
    preprocess_mode: str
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
    last_rtf: float
    active_language: str
    reprocess_count: int
    partial_count: int
    final_count: int
    hallucinations_filtered: int
    delayed_processing: bool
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
    """Pre-roll buffering, continuous chunk monitoring, window-level preprocessing, and two-pass ASR."""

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
        preprocess_mode: PreprocessingMode = "standard",
        vocabulary_prompt: str | None = None,
        precision_whisper: WhisperEngine | None = None,
    ) -> None:
        self.whisper = whisper
        self.precision_whisper = precision_whisper
        self.preprocessor = preprocessor
        self.mode = normalize_inference_mode(mode)
        self.language = language
        self.noise_suppression = noise_suppression
        self.preprocess_mode: PreprocessingMode = preprocess_mode
        self.vocabulary_prompt = vocabulary_prompt
        self.stabilizer = TranscriptStabilizer()

        eff_primary = primary_language or ("en" if language == "auto" else language)
        eff_expected = expected_languages or (
            ["en", "te"] if language == "auto" else [eff_primary]
        )
        eff_constraint = constraint_mode
        if language == "auto" and expected_languages is None and constraint_mode == "single":
            eff_constraint = "unrestricted"
        self.hysteresis = LanguageHysteresisTracker(
            constraint_mode=eff_constraint,
            expected_languages=eff_expected,
            primary_language=eff_primary,
        )

        # Continuous pre-roll (0.35s) prevents onset syllable loss when VAD triggers
        self._preroll_audio: np.ndarray = np.zeros(0, dtype=np.float32)
        self._preroll_max_samples: int = int(0.35 * SAMPLE_RATE)

        # Current utterance raw continuous chunks (high-passed continuously, NOT chunk-gated)
        self._buffer: list[np.ndarray] = []
        self._buffer_samples: int = 0
        self._buffer_speech_chunks: int = 0
        self._buffer_total_chunks: int = 0
        self._buffer_rms_accum: list[float] = []
        self._buffer_start_time: float = 0.0
        self._buffer_first_arrival_monotonic: float = 0.0
        self._silence_samples: int = 0
        self._has_speech_in_buffer: bool = False
        self._last_partial_emit_ts: float = 0.0

        # Context overlap preserved across forced cuts & second-pass refinement
        self._carry_over_audio: np.ndarray = np.zeros(0, dtype=np.float32)
        self._recent_context_audio: np.ndarray = np.zeros(0, dtype=np.float32)

        self._target_window_sec: float = self._initial_window_for_mode(self.mode)
        self._last_preprocessing_ms: float = 0.0
        self._last_inference_ms: float = 0.0
        self._last_e2e_latency_ms: float = 0.0
        self._last_confidence: float = 0.85
        self._last_rtf: float = 0.4
        self._reprocess_count: int = 0
        self._partial_count: int = 0
        self._final_count: int = 0
        self._hallucinations_filtered: int = 0
        self._delayed_processing: bool = False
        self._strategy_reason: str = "Nominal initialization"

    @staticmethod
    def _initial_window_for_mode(mode: str) -> float:
        return {
            "fixed": 2.0,
            "fast": 2.0,
            "balanced": 3.8,
            "precision": 5.5,
            "high_accuracy_recording": 8.0,
        }.get(mode, 3.8)

    def set_mode(self, mode: InferenceMode) -> None:
        self.mode = normalize_inference_mode(mode)
        self._target_window_sec = self._initial_window_for_mode(self.mode)

    def set_preprocess_mode(self, mode: PreprocessingMode) -> None:
        self.preprocess_mode = mode
        self.preprocessor.mode = mode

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
    ) -> tuple[float, float, float, int, str]:
        """Return (target_sec, max_sec, min_silence_sec, beam_size, reason)."""
        cpu = psutil.cpu_percent(interval=None)
        if self.mode == "fixed":
            return 2.0, 2.0, 0.4, 1, "Fixed 2.0s benchmark baseline"
        if self.mode == "fast":
            return 2.0, 3.8, 0.45, 1, "Fast mode: low-latency 2.0s phrase chunks"
        if self.mode == "precision":
            return 5.5, 9.5, 0.85, 4, "Precision mode: extended 5.5s–9.5s VAD-aligned beam=4"
        if self.mode == "high_accuracy_recording":
            return (
                8.0,
                14.0,
                1.1,
                5,
                "High Accuracy Recording: complete clause/sentence capture before decoding",
            )

        # Balanced mode with runtime resource & backlog awareness
        window = 3.8
        max_window = 6.8
        min_silence = 0.65
        beam = 2
        reasons: list[str] = []

        if queue_depth >= 8 or cpu > 84.0 or self._last_rtf > 1.1:
            self._delayed_processing = True
            window = 4.2
            max_window = 7.2
            beam = 1
            reasons.append("reducing beam & skipping partials under CPU/queue backlog")
        elif metrics.snr_db < 8.0:
            self._delayed_processing = False
            window = 4.5
            max_window = 7.5
            beam = 3
            reasons.append("extending window for noisy room context (SNR<8dB)")
        elif self._last_confidence < 0.62:
            self._delayed_processing = False
            window = 4.2
            max_window = 7.2
            beam = 3
            reasons.append("extending window after uncertain segment")
        else:
            self._delayed_processing = False
            reasons.append("balanced pause-aligned window (3.8s target)")

        return window, max_window, min_silence, beam, "; ".join(reasons)

    async def process_chunk(
        self,
        raw_samples: np.ndarray,
        chunk_start_time: float,
        chunk_end_time: float,
        queue_depth: int = 0,
        chunk_received_monotonic: float | None = None,
    ) -> tuple[list[EmittedCaption], AudioMetrics, EngineTelemetry]:
        """Ingest one streaming chunk, maintain pre-roll & continuous state, and emit partials/finals."""
        arrival = chunk_received_monotonic or time.monotonic()
        t_pre0 = time.perf_counter()
        cont_chunk, metrics = self.preprocessor.measure_chunk(raw_samples)
        pre_ms = round((time.perf_counter() - t_pre0) * 1000.0, 2)
        self._last_preprocessing_ms = pre_ms

        target_sec, max_sec, min_silence_sec, beam_size, reason = self._compute_adaptive_window(
            metrics, queue_depth
        )
        self._target_window_sec = target_sec
        self._strategy_reason = reason

        # Prepend pre-roll or previous forced-cut overlap cleanly on new buffer start
        if self._buffer_samples == 0:
            if not metrics.is_speech and self.mode != "fixed":
                # Keep updating rolling pre-roll until real speech onset arrives
                joined_pre = np.concatenate([self._preroll_audio, cont_chunk])
                self._preroll_audio = joined_pre[-self._preroll_max_samples :].copy()
                telemetry = self.get_telemetry(queue_depth=queue_depth, snr_db=metrics.snr_db)
                return [], metrics, telemetry

            self._buffer_start_time = max(0.0, chunk_start_time - (self._preroll_audio.size / SAMPLE_RATE))
            self._buffer_first_arrival_monotonic = arrival
            if self._carry_over_audio.size > 0 and self.mode != "fixed":
                self._buffer.append(self._carry_over_audio)
                self._buffer_samples += int(self._carry_over_audio.size)
                self._buffer_start_time = max(
                    0.0, chunk_start_time - (self._carry_over_audio.size / SAMPLE_RATE)
                )
                self._carry_over_audio = np.zeros(0, dtype=np.float32)
            elif self._preroll_audio.size > 0 and self.mode != "fixed":
                self._buffer.append(self._preroll_audio)
                self._buffer_samples += int(self._preroll_audio.size)
            self._preroll_audio = np.zeros(0, dtype=np.float32)

        self._buffer.append(cont_chunk)
        self._buffer_samples += len(cont_chunk)
        self._buffer_total_chunks += 1
        if metrics.is_speech:
            self._buffer_speech_chunks += 1
            self._has_speech_in_buffer = True
            self._silence_samples = 0
        else:
            self._silence_samples += len(cont_chunk)
        self._buffer_rms_accum.append(metrics.rms)

        buffer_sec = self._buffer_samples / SAMPLE_RATE
        silence_sec = self._silence_samples / SAMPLE_RATE
        emitted: list[EmittedCaption] = []

        should_finalize = False
        forced_cut = False
        if self.mode == "fixed":
            should_finalize = buffer_sec >= 2.0
        else:
            min_speech_flush = 1.0 if self.mode == "fast" else (2.5 if self.mode == "high_accuracy_recording" else 1.4)
            if buffer_sec >= max_sec:
                should_finalize = True
                forced_cut = metrics.is_speech and silence_sec < 0.35
            elif buffer_sec >= target_sec and (not metrics.is_speech or silence_sec >= 0.35):
                should_finalize = True
            elif self._has_speech_in_buffer and buffer_sec >= min_speech_flush and silence_sec >= min_silence_sec:
                should_finalize = True

        # Only generate live partials when mode allows & CPU/queue has headroom
        now = time.monotonic()
        speech_ratio = self._buffer_speech_chunks / max(1, self._buffer_total_chunks)
        mean_rms = float(np.mean(self._buffer_rms_accum)) if self._buffer_rms_accum else metrics.rms

        if (
            not should_finalize
            and self.mode not in ("fixed", "high_accuracy_recording")
            and not self._delayed_processing
            and self._last_rtf < 0.85
            and self._last_inference_ms < 1200.0
            and buffer_sec >= 1.2
            and (now - self._last_partial_emit_ts) >= 1.0
            and metrics.is_speech
        ):
            self._last_partial_emit_ts = now
            raw_partial = np.concatenate(self._buffer)
            proc_partial, _ = self.preprocessor.process_window(
                raw_partial,
                noise_suppression=self.noise_suppression,
                mode=self.preprocess_mode,
            )
            res = await asyncio.to_thread(
                self.whisper.transcribe,
                proc_partial,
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
                        audio_segment=proc_partial,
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
                forced_cut=forced_cut,
            )
            if cap is not None:
                emitted.append(cap)

        telemetry = self.get_telemetry(queue_depth=queue_depth, snr_db=metrics.snr_db)
        return emitted, metrics, telemetry

    async def flush(self, end_time: float) -> EmittedCaption | None:
        """Flush any pending buffered speech cleanly on pause or stop so trailing words are preserved."""
        if self._buffer_samples < int(0.25 * SAMPLE_RATE):
            self._reset_buffer()
            return None
        raw_tail = np.concatenate(self._buffer)
        t_pre0 = time.perf_counter()
        _, metrics = self.preprocessor.measure_chunk(raw_tail[-min(len(raw_tail), 8000) :])
        pre_ms = round((time.perf_counter() - t_pre0) * 1000.0, 2)
        return await self._finalize_buffer(
            end_time=end_time,
            beam_size=2,
            metrics=metrics,
            queue_depth=0,
            preprocessing_ms=pre_ms,
            forced_cut=False,
        )

    @staticmethod
    def _extract_new_words_after_context(
        words: list[dict], context_sec: float, fallback_text: str
    ) -> str:
        if not words:
            return fallback_text
        kept = [
            str(w.get("word", "")).strip()
            for w in words
            if float(w.get("end", 0.0)) > max(0.0, context_sec - 0.10) and str(w.get("word", "")).strip()
        ]
        if not kept:
            return fallback_text
        joined = " ".join(kept)
        # Re-attach punctuation tokens cleanly (e.g. "Friday ." -> "Friday.")
        for punct in (".", ",", "?", "!", ";", ":"):
            joined = joined.replace(f" {punct}", punct)
        return joined

    async def _finalize_buffer(
        self,
        *,
        end_time: float,
        beam_size: int,
        metrics: AudioMetrics,
        queue_depth: int,
        preprocessing_ms: float,
        forced_cut: bool = False,
    ) -> EmittedCaption | None:
        raw_segment = np.concatenate(self._buffer)
        start_time = self._buffer_start_time
        first_arrival = self._buffer_first_arrival_monotonic or time.monotonic()
        speech_ratio = self._buffer_speech_chunks / max(1, self._buffer_total_chunks)
        mean_rms = float(np.mean(self._buffer_rms_accum)) if self._buffer_rms_accum else metrics.rms

        # Preserve 0.75s overlap across forced max-window cuts so words mid-boundary are recovered
        if forced_cut and raw_segment.size > int(1.0 * SAMPLE_RATE):
            self._carry_over_audio = raw_segment[-int(0.75 * SAMPLE_RATE) :].copy()
        else:
            self._carry_over_audio = np.zeros(0, dtype=np.float32)

        self._reset_buffer()

        # Preprocess complete assembled utterance coherently (eliminates 0.5s boundary clicks)
        t_win0 = time.perf_counter()
        segment_audio, win_metrics = self.preprocessor.process_window(
            raw_segment,
            noise_suppression=self.noise_suppression,
            mode=self.preprocess_mode,
        )
        total_pre_ms = round(preprocessing_ms + (time.perf_counter() - t_win0) * 1000.0, 2)

        seg_prob = win_metrics.speech_probability
        if seg_prob < 0.18 and win_metrics.rms < 0.005:
            return None

        prompt = self._build_initial_prompt()
        active_asr = (
            self.precision_whisper
            if (self.mode in ("precision", "high_accuracy_recording") and self.precision_whisper is not None)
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
            snr_db=win_metrics.snr_db,
            speech_frame_ratio=speech_ratio,
            rms=mean_rms,
        )
        if res.silence_hallucination_filtered:
            self._hallucinations_filtered += 1
            return None

        total_inference_ms = res.inference_ms
        reprocessed = False

        # Pass 2 (selective context-expanded refinement): only when warranted and queue is healthy
        second_pass_engine = self.precision_whisper or active_asr
        if (
            self.mode in ("balanced", "precision", "high_accuracy_recording")
            and res.text
            and not self._delayed_processing
            and (
                res.confidence < 0.62
                or res.unexpected_script
                or any(e.get("needs_confirmation") for e in res.entities)
            )
            and queue_depth < 8
            and self._recent_context_audio.size >= int(0.5 * SAMPLE_RATE)
        ):
            ctx_tail = self._recent_context_audio[-int(0.8 * SAMPLE_RATE) :]
            ctx_dur_sec = len(ctx_tail) / SAMPLE_RATE
            combined = np.concatenate([ctx_tail, segment_audio])
            re_res = await asyncio.to_thread(
                second_pass_engine.transcribe,
                combined,
                language=self.language,
                constraint_mode=self.hysteresis.constraint_mode,
                expected_languages=self.hysteresis.expected_languages,
                primary_language=self.hysteresis.primary_language,
                hysteresis=self.hysteresis,
                beam_size=max(3, beam_size + 1),
                initial_prompt=prompt,
                snr_db=win_metrics.snr_db,
                speech_frame_ratio=max(0.25, speech_ratio),
                rms=mean_rms,
            )
            total_inference_ms += re_res.inference_ms
            if re_res.text and not re_res.unexpected_script and re_res.confidence > res.confidence + 0.04:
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
        seg_dur = max(0.2, segment_audio.size / SAMPLE_RATE)
        self._last_inference_ms = round(total_inference_ms, 2)
        self._last_rtf = round((total_inference_ms / 1000.0) / seg_dur, 3)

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
            preprocessing_ms=total_pre_ms,
            inference_ms=round(total_inference_ms, 2),
            e2e_latency_ms=e2e_ms,
            snr_db=win_metrics.snr_db,
            overlapping_speech=win_metrics.overlapping_speech,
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
        self._has_speech_in_buffer = False
        self._buffer_first_arrival_monotonic = 0.0

    def get_telemetry(self, queue_depth: int = 0, snr_db: float = 0.0) -> EngineTelemetry:
        return EngineTelemetry(
            mode=self.mode,
            preprocess_mode=self.preprocess_mode,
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
            last_rtf=self._last_rtf,
            active_language=self.hysteresis.active_language,
            reprocess_count=self._reprocess_count,
            partial_count=self._partial_count,
            final_count=self._final_count,
            hallucinations_filtered=self._hallucinations_filtered,
            delayed_processing=self._delayed_processing,
            strategy_reason=self._strategy_reason,
        )
