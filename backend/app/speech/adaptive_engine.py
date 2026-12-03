"""Adaptive Speech Inference Engine — Speakify's primary engineering contribution.

Dynamically balances latency vs. transcription accuracy by monitoring:
- Audio SNR & noise floor
- Queue depth / backpressure
- Host CPU & RAM utilization
- Speech pause boundaries (VAD endpointing)
- Model token log-prob uncertainty & critical entities

Implements:
- `fixed`: Baseline fixed-window chunking (for reproducible benchmarking comparison)
- `fast`: Short sliding windows for minimum latency
- `accuracy`: Extended VAD-aligned context + higher beam size + reprocessing
- `adaptive`: Dynamic window sizing + selective low-confidence reprocessing
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass
from typing import Literal

import numpy as np
import psutil

from app.audio.preprocessing import SAMPLE_RATE, AudioMetrics, AudioPreprocessor
from app.speech.stabilizer import TranscriptStabilizer
from app.speech.transcriber import TranscriptionResult, WhisperEngine

InferenceMode = Literal["fixed", "fast", "accuracy", "adaptive"]


@dataclass
class EngineTelemetry:
    """Real-time diagnostic telemetry emitted by the Adaptive Inference Engine."""

    mode: str
    target_window_sec: float
    current_buffer_sec: float
    queue_depth: int
    cpu_percent: float
    ram_percent: float
    snr_db: float
    last_inference_ms: float
    last_confidence: float
    reprocess_count: int
    partial_count: int
    final_count: int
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
    inference_ms: float
    snr_db: float
    overlapping_speech: bool
    reprocessed: bool
    audio_segment: np.ndarray  # Passed downstream to diarizer


class AdaptiveInferenceEngine:
    """Adaptive audio segmentation, selective reprocessing, and caption stabilization."""

    def __init__(
        self,
        whisper: WhisperEngine,
        preprocessor: AudioPreprocessor,
        *,
        mode: InferenceMode = "adaptive",
        language: str = "auto",
        noise_suppression: bool = True,
        vocabulary_prompt: str | None = None,
    ) -> None:
        self.whisper = whisper
        self.preprocessor = preprocessor
        self.stabilizer = TranscriptStabilizer()

        self.mode: InferenceMode = mode
        self.language: str = language
        self.noise_suppression: bool = noise_suppression
        self.vocabulary_prompt: str | None = vocabulary_prompt

        self._buffer: list[np.ndarray] = []
        self._buffer_samples: int = 0
        self._buffer_start_time: float = 0.0
        self._silence_samples: int = 0
        self._last_partial_emit_ts: float = 0.0

        # Adaptive state
        self._target_window_sec: float = self._initial_window_for_mode(mode)
        self._last_inference_ms: float = 0.0
        self._last_confidence: float = 0.85
        self._reprocess_count: int = 0
        self._partial_count: int = 0
        self._final_count: int = 0
        self._strategy_reason: str = "Nominal initialization"
        self._recent_context_audio: np.ndarray = np.zeros(0, dtype=np.float32)

    @staticmethod
    def _initial_window_for_mode(mode: InferenceMode) -> float:
        return {
            "fixed": 2.0,
            "fast": 1.1,
            "accuracy": 3.4,
            "adaptive": 2.2,
        }.get(mode, 2.2)

    def set_mode(self, mode: InferenceMode) -> None:
        self.mode = mode
        self._target_window_sec = self._initial_window_for_mode(mode)

    def _compute_adaptive_window(self, metrics: AudioMetrics, queue_depth: int) -> tuple[float, int, str]:
        """Compute (target_window_sec, beam_size, reason) based on live system & audio signals."""
        cpu = psutil.cpu_percent(interval=None)
        if self.mode == "fixed":
            return 2.0, 1, "Fixed 2.0s baseline window"
        if self.mode == "fast":
            return 1.1, 1, "Fast mode: low-latency 1.1s chunks"
        if self.mode == "accuracy":
            return 3.5, 4, "Accuracy mode: extended 3.5s VAD-aligned beam=4"

        # Adaptive mode logic
        window = 2.2
        beam = 2
        reasons: list[str] = []

        if queue_depth >= 12 or cpu > 82.0:
            window = 1.4
            beam = 1
            reasons.append("reducing window due to queue/CPU pressure")
        elif metrics.snr_db < 8.0:
            window = 3.2
            beam = 3
            reasons.append("expanding context due to noisy audio (SNR<8dB)")
        elif self._last_confidence < 0.62:
            window = 3.0
            beam = 3
            reasons.append("expanding context due to low prior confidence")
        elif self._last_inference_ms > 900.0:
            window = 1.6
            beam = 1
            reasons.append("tightening beam to keep latency responsive")
        else:
            reasons.append("balanced adaptive window")

        return window, beam, "; ".join(reasons)

    async def process_chunk(
        self,
        raw_samples: np.ndarray,
        chunk_start_time: float,
        chunk_end_time: float,
        queue_depth: int = 0,
    ) -> tuple[list[EmittedCaption], AudioMetrics, EngineTelemetry]:
        """Ingest one audio chunk, apply preprocessing, and emit partial/final captions when ready."""
        processed, metrics = self.preprocessor.process(
            raw_samples,
            noise_suppression=self.noise_suppression,
        )

        target_sec, beam_size, reason = self._compute_adaptive_window(metrics, queue_depth)
        self._target_window_sec = target_sec
        self._strategy_reason = reason

        if self._buffer_samples == 0:
            self._buffer_start_time = chunk_start_time

        self._buffer.append(processed)
        self._buffer_samples += len(processed)

        if metrics.is_speech:
            self._silence_samples = 0
        else:
            self._silence_samples += len(processed)

        buffer_sec = self._buffer_samples / SAMPLE_RATE
        silence_sec = self._silence_samples / SAMPLE_RATE
        emitted: list[EmittedCaption] = []

        # Determine if we should finalize the current buffer
        should_finalize = False
        if self.mode == "fixed":
            should_finalize = buffer_sec >= 2.0
        else:
            min_speech_flush = 0.7 if self.mode == "fast" else 0.9
            if buffer_sec >= target_sec:
                should_finalize = True
            elif buffer_sec >= min_speech_flush and silence_sec >= 0.55:
                should_finalize = True

        now = time.monotonic()
        # Emit quick partial update while speech is still accumulating
        if (
            not should_finalize
            and self.mode != "fixed"
            and buffer_sec >= 0.85
            and (now - self._last_partial_emit_ts) >= 0.75
            and metrics.is_speech
        ):
            self._last_partial_emit_ts = now
            partial_audio = np.concatenate(self._buffer)
            res = await asyncio.to_thread(
                self.whisper.transcribe,
                partial_audio,
                language=self.language,
                beam_size=1,
                initial_prompt=self.vocabulary_prompt,
                snr_db=metrics.snr_db,
            )
            partial_text = self.stabilizer.stabilize_partial(res.text)
            if partial_text:
                self._partial_count += 1
                self._last_inference_ms = res.inference_ms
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
                        inference_ms=res.inference_ms,
                        snr_db=metrics.snr_db,
                        overlapping_speech=metrics.overlapping_speech,
                        reprocessed=False,
                        audio_segment=partial_audio,
                    )
                )

        if should_finalize:
            cap = await self._finalize_buffer(
                end_time=chunk_end_time,
                beam_size=beam_size,
                metrics=metrics,
                queue_depth=queue_depth,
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
        _, metrics = self.preprocessor.process(audio, noise_suppression=False, normalize=False)
        return await self._finalize_buffer(
            end_time=end_time,
            beam_size=2,
            metrics=metrics,
            queue_depth=0,
        )

    async def _finalize_buffer(
        self,
        *,
        end_time: float,
        beam_size: int,
        metrics: AudioMetrics,
        queue_depth: int,
    ) -> EmittedCaption | None:
        segment_audio = np.concatenate(self._buffer)
        start_time = self._buffer_start_time
        self._reset_buffer()

        # Skip pure silence segments to prevent Whisper hallucinations
        seg_prob = self.preprocessor.vad.speech_probability(segment_audio, SAMPLE_RATE)
        if seg_prob < 0.22 and float(np.sqrt(np.mean(segment_audio**2) + 1e-12)) < 0.008:
            return None

        res: TranscriptionResult = await asyncio.to_thread(
            self.whisper.transcribe,
            segment_audio,
            language=self.language,
            beam_size=beam_size,
            initial_prompt=self.vocabulary_prompt,
            snr_db=metrics.snr_db,
        )

        reprocessed = False
        # Selective reprocessing in Adaptive & Accuracy modes when confidence is low and queue permits
        if (
            self.mode in ("adaptive", "accuracy")
            and res.text
            and (res.confidence < 0.62 or any(e.get("needs_confirmation") for e in res.entities))
            and queue_depth < 10
            and self._recent_context_audio.size > 0
        ):
            combined = np.concatenate([self._recent_context_audio[-SAMPLE_RATE:], segment_audio])
            re_res = await asyncio.to_thread(
                self.whisper.transcribe,
                combined,
                language=self.language,
                beam_size=max(3, beam_size + 1),
                initial_prompt=self.vocabulary_prompt,
                snr_db=metrics.snr_db,
            )
            if re_res.text and re_res.confidence > res.confidence + 0.04:
                res = re_res
                reprocessed = True
                self._reprocess_count += 1

        # Retain 1.0s tail context for selective reprocessing
        self._recent_context_audio = segment_audio[-SAMPLE_RATE:].copy()

        stab = self.stabilizer.commit_final(res.text)
        self._last_inference_ms = res.inference_ms
        if stab.is_duplicate or not stab.emitted_text:
            return None

        self._final_count += 1
        self._last_confidence = res.confidence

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
            inference_ms=res.inference_ms,
            snr_db=metrics.snr_db,
            overlapping_speech=metrics.overlapping_speech,
            reprocessed=reprocessed,
            audio_segment=segment_audio,
        )

    def _reset_buffer(self) -> None:
        self._buffer.clear()
        self._buffer_samples = 0
        self._silence_samples = 0

    def get_telemetry(self, queue_depth: int = 0, snr_db: float = 0.0) -> EngineTelemetry:
        return EngineTelemetry(
            mode=self.mode,
            target_window_sec=round(self._target_window_sec, 2),
            current_buffer_sec=round(self._buffer_samples / SAMPLE_RATE, 2),
            queue_depth=queue_depth,
            cpu_percent=round(psutil.cpu_percent(interval=None), 1),
            ram_percent=round(psutil.virtual_memory().percent, 1),
            snr_db=round(snr_db, 2),
            last_inference_ms=round(self._last_inference_ms, 1),
            last_confidence=round(self._last_confidence, 3),
            reprocess_count=self._reprocess_count,
            partial_count=self._partial_count,
            final_count=self._final_count,
            strategy_reason=self._strategy_reason,
        )
