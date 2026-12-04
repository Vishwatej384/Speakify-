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
from app.diarization.diarizer import OnlineSpeakerDiarizer
from app.speech.adaptive_engine import AdaptiveInferenceEngine
from app.speech.language_utils import extract_critical_entities
from app.speech.transcriber import WhisperEngine


@dataclass
class EvaluationMetrics:
    wer: float
    raw_wer: float
    cer: float
    critical_info_accuracy: float
    language_accuracy: float
    der: float | None
    median_latency_ms: float
    p95_latency_ms: float
    median_e2e_ms: float
    p95_e2e_ms: float
    rtf: float
    avg_cpu_percent: float
    peak_memory_mb: float
    audio_duration_sec: float
    segments_evaluated: int
    wrong_language_rate: float = 0.0
    unexpected_script_rate: float = 0.0
    hallucinations_filtered: int = 0
    evaluation_split: str = "synthetic_held_out"

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_asr_text(text: str) -> str:
    """Standard ASR text normalization: lowercase, normalize time/unit tokens, strip punctuation."""
    t = text.strip().lower()
    t = t.replace("p.m.", "pm").replace("a.m.", "am")
    t = re.sub(r"\b(\d+)\s*(pm|am)\b", r"\1 \2", t)
    t = t.replace("back end", "backend").replace("back-end", "backend")
    # Preserve Unicode letters (Telugu/Devanagari/Tamil/Latin) and digits; drop punctuation
    t = re.sub(r"[^\w\s\u0C00-\u0C7F\u0900-\u097F\u0B80-\u0BFF]", " ", t)
    return " ".join(t.split())


def compute_wer_cer(reference: str, hypothesis: str) -> tuple[float, float]:
    """Compute normalized Word Error Rate and Character Error Rate via jiwer."""
    ref_norm = normalize_asr_text(reference)
    hyp_norm = normalize_asr_text(hypothesis)
    if not ref_norm:
        return (0.0 if not hyp_norm else 1.0), (0.0 if not hyp_norm else 1.0)
    if not hyp_norm:
        return 1.0, 1.0
    wer = float(jiwer.wer(ref_norm, hyp_norm))
    cer = float(jiwer.cer(ref_norm, hyp_norm))
    return round(min(2.0, wer), 4), round(min(2.0, cer), 4)


def compute_raw_wer(reference: str, hypothesis: str) -> float:
    """Compute unnormalized lowercase whitespace-token WER."""
    ref_clean = " ".join(reference.strip().lower().split())
    hyp_clean = " ".join(hypothesis.strip().lower().split())
    if not ref_clean:
        return 0.0 if not hyp_clean else 1.0
    if not hyp_clean:
        return 1.0
    return round(min(2.0, float(jiwer.wer(ref_clean, hyp_clean))), 4)


def compute_critical_info_accuracy(reference: str, hypothesis: str) -> float:
    """Measure recall of critical entities (numbers, dates, times, phones, names) in hypothesis."""
    ref_entities = extract_critical_entities(reference)
    ref_tokens = {normalize_asr_text(e["text"]) for e in ref_entities}
    for num in re.findall(r"\b\d+(?::\d+)?\b", reference.lower()):
        ref_tokens.add(normalize_asr_text(num))
    ref_tokens = {t for t in ref_tokens if t}
    if not ref_tokens:
        return 1.0
    hyp_norm = normalize_asr_text(hypothesis)
    matched = sum(1 for tok in ref_tokens if tok in hyp_norm)
    return round(matched / len(ref_tokens), 4)


def compute_der(
    reference_turns: list[tuple[float, float, str]],
    predicted_turns: list[tuple[float, float, str]],
) -> float | None:
    """Compute Diarization Error Rate over a 100ms time grid using greedy speaker mapping."""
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
            if pred_spk is None or pred_spk == "Speaker unclear":
                errors += 1
            else:
                mapped = speaker_map.setdefault(pred_spk, ref_spk)
                if mapped != ref_spk:
                    errors += 1
        t += step

    if total_speech == 0:
        return None
    return round(errors / total_speech, 4)


def compute_overlap_precision_recall(
    reference_overlap_windows: list[tuple[float, float]],
    predicted_overlap_windows: list[tuple[float, float]],
) -> dict:
    """Measure 100ms-grid overlap detection precision and recall."""
    if not reference_overlap_windows and not predicted_overlap_windows:
        return {"precision": 1.0, "recall": 1.0}
    max_t = max([e for _, e in reference_overlap_windows + predicted_overlap_windows] + [0.0])
    tp = fp = fn = 0
    t = 0.0
    while t < max_t:
        r = any(s <= t < e for s, e in reference_overlap_windows)
        p = any(s <= t < e for s, e in predicted_overlap_windows)
        if r and p:
            tp += 1
        elif p and not r:
            fp += 1
        elif r and not p:
            fn += 1
        t += 0.1
    prec = round(tp / (tp + fp), 4) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
    rec = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 1.0
    return {"precision": prec, "recall": rec}


async def run_pipeline_benchmark(
    *,
    audio: np.ndarray,
    reference_text: str,
    reference_language: str,
    mode: str,
    noise_suppression: bool,
    vocabulary_prompt: str | None = None,
    whisper: WhisperEngine | None = None,
    reference_turns: list[tuple[float, float, str]] | None = None,
    evaluation_split: str = "synthetic_held_out",
) -> dict:
    """Run an end-to-end audio benchmark separating pure ASR inference vs E2E chunk-to-caption latency."""
    engine_asr = whisper or WhisperEngine()
    pre = AudioPreprocessor()
    diarizer = OnlineSpeakerDiarizer()
    constraint_mode = "constrained_multi" if reference_language == "mixed" else "single"
    expected_langs = ["en", "te"] if reference_language == "mixed" else [reference_language]
    primary_lang = "en" if reference_language == "mixed" else reference_language
    adaptive = AdaptiveInferenceEngine(
        engine_asr,
        pre,
        mode=mode,  # type: ignore[arg-type]
        language="auto" if reference_language == "mixed" else reference_language,
        constraint_mode=constraint_mode,
        expected_languages=expected_langs,
        primary_language=primary_lang,
        noise_suppression=noise_suppression,
        vocabulary_prompt=vocabulary_prompt,
    )

    audio_dur = len(audio) / SAMPLE_RATE
    chunk_len = int(0.5 * SAMPLE_RATE)
    inference_latencies: list[float] = []
    e2e_latencies: list[float] = []
    cpu_samples: list[float] = []
    hypotheses: list[str] = []
    detected_langs: list[str] = []
    unexpected_hits = 0
    predicted_turns: list[tuple[float, float, str]] = []

    proc = psutil.Process()
    t_wall_start = time.perf_counter()

    for idx in range(0, len(audio), chunk_len):
        chunk = audio[idx : idx + chunk_len]
        s_t = idx / SAMPLE_RATE
        e_t = (idx + len(chunk)) / SAMPLE_RATE
        emitted, _, _ = await adaptive.process_chunk(
            chunk,
            s_t,
            e_t,
            queue_depth=0,
            chunk_received_monotonic=time.monotonic(),
        )
        cpu_samples.append(psutil.cpu_percent(interval=None))
        for cap in emitted:
            if cap.is_final:
                hypotheses.append(cap.text)
                detected_langs.append(cap.language)
                if getattr(cap, "unexpected_script", False):
                    unexpected_hits += 1
                inference_latencies.append(cap.inference_ms)
                e2e_latencies.append(cap.e2e_latency_ms)
                attrib = diarizer.assign_speaker(
                    cap.audio_segment, overlapping_speech=cap.overlapping_speech
                )
                predicted_turns.append((cap.start_time, cap.end_time, attrib.speaker_label))

    tail = await adaptive.flush(audio_dur)
    if tail and tail.text:
        hypotheses.append(tail.text)
        detected_langs.append(tail.language)
        if getattr(tail, "unexpected_script", False):
            unexpected_hits += 1
        inference_latencies.append(tail.inference_ms)
        e2e_latencies.append(tail.e2e_latency_ms)
        attrib = diarizer.assign_speaker(
            tail.audio_segment, overlapping_speech=tail.overlapping_speech
        )
        predicted_turns.append((tail.start_time, tail.end_time, attrib.speaker_label))

    total_wall = time.perf_counter() - t_wall_start
    full_hyp = " ".join(hypotheses).strip()
    wer, cer = compute_wer_cer(reference_text, full_hyp)
    raw_wer = compute_raw_wer(reference_text, full_hyp)
    crit_acc = compute_critical_info_accuracy(reference_text, full_hyp)
    der = compute_der(reference_turns or [], predicted_turns) if reference_turns else None

    if reference_language == "mixed":
        lang_acc = 1.0 if any(lang in ("te", "en") for lang in detected_langs) else 0.0
    else:
        lang_acc = (
            round(
                sum(1 for lang in detected_langs if lang == reference_language)
                / len(detected_langs),
                4,
            )
            if detected_langs
            else 0.0
        )

    telemetry_dict = adaptive.get_telemetry().to_dict()
    wrong_lang_rate = round(1.0 - lang_acc, 4) if detected_langs else 0.0
    unexpected_rate = round(unexpected_hits / max(len(hypotheses), 1), 4) if hypotheses else 0.0

    inf_arr = np.array(inference_latencies if inference_latencies else [0.0], dtype=np.float64)
    e2e_arr = np.array(e2e_latencies if e2e_latencies else [0.0], dtype=np.float64)
    metrics = EvaluationMetrics(
        wer=wer,
        raw_wer=raw_wer,
        cer=cer,
        critical_info_accuracy=crit_acc,
        language_accuracy=lang_acc,
        der=der,
        median_latency_ms=round(float(np.median(inf_arr)), 2),
        p95_latency_ms=round(float(np.percentile(inf_arr, 95)), 2),
        median_e2e_ms=round(float(np.median(e2e_arr)), 2),
        p95_e2e_ms=round(float(np.percentile(e2e_arr, 95)), 2),
        rtf=round(total_wall / max(audio_dur, 0.01), 4),
        avg_cpu_percent=round(float(np.mean(cpu_samples)) if cpu_samples else 0.0, 2),
        peak_memory_mb=round(proc.memory_info().rss / (1024**2), 2),
        audio_duration_sec=round(audio_dur, 2),
        segments_evaluated=len(hypotheses),
        wrong_language_rate=wrong_lang_rate,
        unexpected_script_rate=unexpected_rate,
        hallucinations_filtered=int(telemetry_dict.get("hallucinations_filtered", 0)),
        evaluation_split=evaluation_split,
    )

    return {
        "metrics": metrics.to_dict(),
        "hypothesis": full_hyp,
        "reference": reference_text,
        "predicted_turns": predicted_turns,
        "telemetry": telemetry_dict,
        "hardware": detect_hardware().to_dict(),
    }
