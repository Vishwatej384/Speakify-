"""Genuine AI performance evaluation & reproducible benchmarking module."""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass

import jiwer
import numpy as np
import psutil

from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor
from app.config import detect_hardware
from app.speech.adaptive_engine import AdaptiveInferenceEngine
from app.speech.language_utils import extract_critical_entities
from app.speech.transcriber import WhisperEngine


@dataclass
class EvaluationMetrics:
    wer: float
    cer: float
    critical_info_accuracy: float
    language_accuracy: float
    der: float | None
    median_latency_ms: float
    p95_latency_ms: float
    rtf: float
    avg_cpu_percent: float
    peak_memory_mb: float
    audio_duration_sec: float
    segments_evaluated: int

    def to_dict(self) -> dict:
        return asdict(self)


def compute_wer_cer(reference: str, hypothesis: str) -> tuple[float, float]:
    """Compute genuine Word Error Rate and Character Error Rate via jiwer."""
    ref_clean = " ".join(reference.strip().lower().split())
    hyp_clean = " ".join(hypothesis.strip().lower().split())
    if not ref_clean:
        return (0.0 if not hyp_clean else 1.0), (0.0 if not hyp_clean else 1.0)
    if not hyp_clean:
        return 1.0, 1.0
    wer = float(jiwer.wer(ref_clean, hyp_clean))
    cer = float(jiwer.cer(ref_clean, hyp_clean))
    return round(min(2.0, wer), 4), round(min(2.0, cer), 4)


def compute_critical_info_accuracy(reference: str, hypothesis: str) -> float:
    """Measure recall of critical entities (numbers, dates, times, phones, names) in hypothesis."""
    ref_entities = extract_critical_entities(reference)
    # Also extract numeric tokens explicitly
    ref_tokens = {e["text"].lower() for e in ref_entities}
    ref_tokens.update(re.findall(r"\b\d+(?::\d+)?\b", reference.lower()))
    if not ref_tokens:
        return 1.0
    hyp_lower = hypothesis.lower()
    matched = sum(1 for tok in ref_tokens if tok in hyp_lower)
    return round(matched / len(ref_tokens), 4)


def compute_der(
    reference_turns: list[tuple[float, float, str]],
    predicted_turns: list[tuple[float, float, str]],
) -> float | None:
    """Compute simplified Diarization Error Rate over overlapping time grid (100ms step)."""
    if not reference_turns:
        return None
    max_t = max(end for _, end, _ in reference_turns)
    if max_t <= 0:
        return None

    step = 0.1
    total_speech = 0
    errors = 0
    speaker_map: dict[str, str] = {}

    t = 0.0
    while t < max_t:
        ref_spk = next((spk for s, e, spk in reference_turns if s <= t < e), None)
        pred_spk = next((spk for s, e, spk in predicted_turns if s <= t < e), None)
        if ref_spk is not None:
            total_speech += 1
            if pred_spk is None:
                errors += 1
            else:
                mapped = speaker_map.setdefault(pred_spk, ref_spk)
                if mapped != ref_spk:
                    errors += 1
        t += step

    if total_speech == 0:
        return None
    return round(errors / total_speech, 4)


async def run_pipeline_benchmark(
    *,
    audio: np.ndarray,
    reference_text: str,
    reference_language: str,
    mode: str,
    noise_suppression: bool,
    vocabulary_prompt: str | None = None,
    whisper: WhisperEngine | None = None,
) -> dict:
    """Run an actual end-to-end audio benchmark through Speakify's preprocessing + ASR engine."""
    engine_asr = whisper or WhisperEngine()
    pre = AudioPreprocessor()
    adaptive = AdaptiveInferenceEngine(
        engine_asr,
        pre,
        mode=mode,  # type: ignore[arg-type]
        language="auto",
        noise_suppression=noise_suppression,
        vocabulary_prompt=vocabulary_prompt,
    )

    audio_dur = len(audio) / SAMPLE_RATE
    chunk_len = int(0.5 * SAMPLE_RATE)  # 500ms simulated streaming chunks
    latencies: list[float] = []
    cpu_samples: list[float] = []
    hypotheses: list[str] = []
    detected_langs: list[str] = []

    proc = psutil.Process()
    t_wall_start = time.perf_counter()

    for idx in range(0, len(audio), chunk_len):
        chunk = audio[idx : idx + chunk_len]
        s_t = idx / SAMPLE_RATE
        e_t = (idx + len(chunk)) / SAMPLE_RATE
        t0 = time.perf_counter()
        emitted, _, _ = await adaptive.process_chunk(chunk, s_t, e_t, queue_depth=0)
        cpu_samples.append(psutil.cpu_percent(interval=None))
        for cap in emitted:
            if cap.is_final:
                hypotheses.append(cap.text)
                detected_langs.append(cap.language)
                latencies.append((time.perf_counter() - t0) * 1000.0 + cap.inference_ms)

    tail = await adaptive.flush(audio_dur)
    if tail and tail.text:
        hypotheses.append(tail.text)
        detected_langs.append(tail.language)
        latencies.append(tail.inference_ms)

    total_wall = time.perf_counter() - t_wall_start
    full_hyp = " ".join(hypotheses).strip()
    wer, cer = compute_wer_cer(reference_text, full_hyp)
    crit_acc = compute_critical_info_accuracy(reference_text, full_hyp)
    lang_acc = (
        round(
            sum(1 for lang in detected_langs if lang == reference_language) / len(detected_langs),
            4,
        )
        if detected_langs
        else 0.0
    )

    lat_arr = np.array(latencies if latencies else [0.0], dtype=np.float64)
    metrics = EvaluationMetrics(
        wer=wer,
        cer=cer,
        critical_info_accuracy=crit_acc,
        language_accuracy=lang_acc,
        der=None,
        median_latency_ms=round(float(np.median(lat_arr)), 2),
        p95_latency_ms=round(float(np.percentile(lat_arr, 95)), 2),
        rtf=round(total_wall / max(audio_dur, 0.01), 4),
        avg_cpu_percent=round(float(np.mean(cpu_samples)) if cpu_samples else 0.0, 2),
        peak_memory_mb=round(proc.memory_info().rss / (1024**2), 2),
        audio_duration_sec=round(audio_dur, 2),
        segments_evaluated=len(hypotheses),
    )

    return {
        "metrics": metrics.to_dict(),
        "hypothesis": full_hyp,
        "reference": reference_text,
        "telemetry": adaptive.get_telemetry().to_dict(),
        "hardware": detect_hardware().to_dict(),
    }
