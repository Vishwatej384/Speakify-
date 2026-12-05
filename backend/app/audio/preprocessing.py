"""Stateful audio preprocessing pipeline: DC removal, continuous high-pass, mode-aware noise suppression, Silero VAD, SNR & overlap detection."""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass
from typing import Literal

import noisereduce as nr
import numpy as np
from scipy import signal

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
PreprocessingMode = Literal["raw", "standard", "noisy"]


@dataclass
class AudioMetrics:
    """Measured acoustic quality and speech activity telemetry for an audio chunk or window."""

    rms: float
    peak: float
    snr_db: float
    noise_floor_db: float
    clipping_ratio: float
    speech_probability: float
    is_speech: bool
    overlap_score: float
    overlapping_speech: bool
    quality_label: str  # good | fair | noisy | clipping | silent
    vad_mode: str = "energy"

    def to_dict(self) -> dict:
        return asdict(self)


class SileroVADDetector:
    """Thread-safe Silero VAD wrapper with stateful streaming & spectral energy fallback."""

    def __init__(self, threshold: float = 0.42) -> None:
        self.threshold = threshold
        self._lock = threading.Lock()
        self._model = None
        self._load_attempted = False
        self._using_silero = False

    def _ensure_loaded(self) -> None:
        if self._load_attempted:
            return
        with self._lock:
            if self._load_attempted:
                return
            self._load_attempted = True
            try:
                from silero_vad import load_silero_vad

                self._model = load_silero_vad(onnx=True)
                self._using_silero = True
                logger.info("Silero VAD (ONNX) loaded successfully.")
            except Exception as exc:
                logger.warning("Silero VAD unavailable (%s); using spectral energy VAD fallback.", exc)
                self._model = None
                self._using_silero = False

    def reset_states(self) -> None:
        if self._model is not None and hasattr(self._model, "reset_states"):
            try:
                with self._lock:
                    self._model.reset_states()
            except Exception:
                pass

    @property
    def is_silero_active(self) -> bool:
        self._ensure_loaded()
        return self._using_silero

    def speech_probability(
        self,
        audio: np.ndarray,
        sample_rate: int = SAMPLE_RATE,
        *,
        preserve_state: bool = False,
    ) -> float:
        """Return max speech probability in [0.0, 1.0] across 512-sample frames."""
        if audio.size == 0:
            return 0.0

        self._ensure_loaded()
        if self._model is not None:
            try:
                import torch

                win = 512 if sample_rate == 16000 else 256
                probs: list[float] = []
                with self._lock:
                    if not preserve_state and hasattr(self._model, "reset_states"):
                        self._model.reset_states()
                    for idx in range(0, len(audio) - win + 1, win):
                        frame = torch.from_numpy(audio[idx : idx + win].astype(np.float32))
                        prob = float(self._model(frame, sample_rate).item())
                        probs.append(prob)
                if probs:
                    return float(max(probs))
            except Exception as exc:
                logger.debug("Silero inference fallback triggered: %s", exc)

        # Spectral speech-band (250Hz-3800Hz) energy ratio fallback preserving quiet syllables
        rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
        if rms < 0.0025:
            return 0.05
        freqs = np.fft.rfftfreq(len(audio), d=1.0 / sample_rate)
        mag = np.abs(np.fft.rfft(audio))
        speech_band = (freqs >= 250) & (freqs <= 3800)
        total_energy = float(np.sum(mag**2) + 1e-12)
        band_ratio = float(np.sum(mag[speech_band] ** 2) / total_energy)
        score = min(1.0, max(0.0, (rms * 16.0) * (0.45 + 0.8 * band_ratio)))
        return round(score, 4)


class AudioPreprocessor:
    """Configurable audio preprocessing pipeline with continuous filter state and mode control.

    Modes:
    - `raw`: DC offset removal + continuous 65Hz rumble filter + clipping guard only.
    - `standard`: Continuous 80Hz high-pass + gentle spectral suppression when SNR < 18 dB + safe normalization.
    - `noisy`: Stronger spectral gating + noise profile tracking + gain compensation for loud rooms.
    """

    def __init__(self, vad_threshold: float = 0.42, mode: PreprocessingMode = "standard") -> None:
        self.vad = SileroVADDetector(threshold=vad_threshold)
        self.mode: PreprocessingMode = mode
        self._noise_floor_rms: float = 0.004
        self._noise_profile: np.ndarray | None = None
        # Continuous 2nd-order Butterworth high-pass coefficients & running filter state
        self._hp_b, self._hp_a = signal.butter(2, 80.0 / (SAMPLE_RATE / 2.0), btype="highpass")
        self._hp_zi: np.ndarray = signal.lfilter_zi(self._hp_b, self._hp_a).astype(np.float64) * 0.0

    def reset_noise_profile(self) -> None:
        self._noise_floor_rms = 0.004
        self._noise_profile = None
        self._hp_zi = signal.lfilter_zi(self._hp_b, self._hp_a).astype(np.float64) * 0.0
        self.vad.reset_states()

    def _estimate_overlap(self, audio: np.ndarray, is_speech: bool, snr_db: float) -> tuple[float, bool]:
        """Acoustic detector for simultaneous overlapping speakers."""
        if not is_speech or len(audio) < 4096 or snr_db < 3.0:
            return 0.0, False

        frame_len = 512
        hop = 256
        freqs = np.fft.rfftfreq(frame_len, d=1.0 / SAMPLE_RATE)
        voiced_mask = (freqs >= 100) & (freqs <= 2000)
        min_lag, max_lag = int(SAMPLE_RATE / 360), int(SAMPLE_RATE / 75)

        ac_peaks: list[float] = []
        margins: list[float] = []
        voiced_flats: list[float] = []
        rms_vals: list[float] = []

        for i in range(0, len(audio) - frame_len + 1, hop):
            frame = audio[i : i + frame_len]
            rms = float(np.sqrt(np.mean(frame**2)))
            rms_vals.append(rms)
            if rms < 0.02:
                continue

            spec = np.abs(np.fft.rfft(frame * np.hanning(frame_len))) + 1e-10
            vspec = spec[voiced_mask]
            voiced_flats.append(float(np.exp(np.mean(np.log(vspec))) / np.mean(vspec)))

            fz = frame - np.mean(frame)
            ac = np.correlate(fz, fz, mode="full")[frame_len - 1 :]
            if ac[0] <= 1e-8:
                continue
            seg = (ac / ac[0])[min_lag:max_lag]
            best = int(np.argmax(seg))
            p_val = float(seg[best])
            mask = np.ones_like(seg, dtype=bool)
            mask[max(0, best - 5) : min(len(seg), best + 6)] = False
            second = float(np.max(seg[mask])) if np.any(mask) else 0.0
            ac_peaks.append(p_val)
            margins.append(p_val - second)

        if len(ac_peaks) < 4:
            return 0.0, False

        active_ratio = float(np.mean(np.array(rms_vals) > 0.025))
        ac_peak_med = float(np.median(ac_peaks))
        margin_med = float(np.median(margins))
        flat_med = float(np.median(voiced_flats))

        score = 0.0
        if ac_peak_med < 0.62:
            score += min(0.45, (0.62 - ac_peak_med) * 3.0)
        if margin_med < 0.13:
            score += min(0.30, (0.13 - margin_med) * 4.5)
        if flat_med > 0.32 and active_ratio > 0.72:
            score += min(0.30, (flat_med - 0.32) * 3.0 + (active_ratio - 0.72) * 0.8)

        score = round(min(1.0, max(0.0, score)), 3)
        return score, score >= 0.35

    def measure_chunk(self, pcm_float32: np.ndarray) -> tuple[np.ndarray, AudioMetrics]:
        """Apply continuous DC + stateful high-pass filtering and measure streaming chunk metrics.

        Crucially avoids per-chunk spectral gating or step gain changes, eliminating 0.5s
        amplitude discontinuities before utterances are assembled for ASR.
        """
        if pcm_float32.size == 0:
            return pcm_float32.astype(np.float32), self._empty_metrics()

        audio = np.nan_to_num(pcm_float32.astype(np.float32, copy=True), nan=0.0, posinf=1.0, neginf=-1.0)
        peak = float(np.max(np.abs(audio)))
        clipping_ratio = float(np.mean(np.abs(audio) >= 0.98))

        # DC removal using bounded running mean estimate rather than hard block mean jump
        audio = audio - float(np.mean(audio)) * 0.5
        if len(audio) >= 16:
            filtered, self._hp_zi = signal.lfilter(self._hp_b, self._hp_a, audio, zi=self._hp_zi)
            audio = filtered.astype(np.float32)

        raw_rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
        speech_prob = self.vad.speech_probability(audio, SAMPLE_RATE, preserve_state=True)
        is_speech = speech_prob >= self.vad.threshold or raw_rms >= max(0.015, self._noise_floor_rms * 2.5)

        if not is_speech and raw_rms > 1e-5:
            self._noise_floor_rms = 0.88 * self._noise_floor_rms + 0.12 * raw_rms
            if len(audio) >= 2048:
                self._noise_profile = audio[:4096].copy()

        noise_floor_rms = max(self._noise_floor_rms, 1e-5)
        snr_db = round(max(-10.0, min(45.0, float(20.0 * np.log10(max(raw_rms, 1e-6) / noise_floor_rms)))), 2)
        noise_floor_db = round(float(20.0 * np.log10(noise_floor_rms)), 2)

        overlap_score, overlapping_speech = self._estimate_overlap(audio, is_speech, snr_db)
        quality_label = self._classify_quality(clipping_ratio, is_speech, raw_rms, snr_db)

        metrics = AudioMetrics(
            rms=round(raw_rms, 5),
            peak=round(peak, 5),
            snr_db=snr_db,
            noise_floor_db=noise_floor_db,
            clipping_ratio=round(clipping_ratio, 5),
            speech_probability=round(speech_prob, 4),
            is_speech=is_speech,
            overlap_score=overlap_score,
            overlapping_speech=overlapping_speech,
            quality_label=quality_label,
            vad_mode="silero-onnx" if self.vad.is_silero_active else "spectral-energy",
        )
        return audio, metrics

    def process_window(
        self,
        window_float32: np.ndarray,
        *,
        noise_suppression: bool = True,
        mode: PreprocessingMode | None = None,
        normalize: bool = True,
    ) -> tuple[np.ndarray, AudioMetrics]:
        """Cleanly preprocess a complete assembled speech window or file without chunk-edge artifacts."""
        if window_float32.size == 0:
            return window_float32.astype(np.float32), self._empty_metrics()

        eff_mode = mode or self.mode
        audio = np.nan_to_num(window_float32.astype(np.float32, copy=True), nan=0.0, posinf=1.0, neginf=-1.0)
        peak = float(np.max(np.abs(audio)))
        clipping_ratio = float(np.mean(np.abs(audio) >= 0.98))

        audio = audio - float(np.mean(audio))
        if len(audio) >= 16:
            zi = signal.lfilter_zi(self._hp_b, self._hp_a) * float(audio[0])
            audio, _ = signal.lfilter(self._hp_b, self._hp_a, audio, zi=zi)
            audio = audio.astype(np.float32)

        raw_rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
        speech_prob = self.vad.speech_probability(audio, SAMPLE_RATE, preserve_state=False)
        is_speech = speech_prob >= self.vad.threshold or raw_rms >= max(0.014, self._noise_floor_rms * 2.2)

        noise_floor_rms = max(self._noise_floor_rms, 1e-5)
        snr_db = round(max(-10.0, min(45.0, float(20.0 * np.log10(max(raw_rms, 1e-6) / noise_floor_rms)))), 2)
        noise_floor_db = round(float(20.0 * np.log10(noise_floor_rms)), 2)

        processed = audio
        # Apply spectral noise reduction conservatively on the full coherent window only
        should_denoise = noise_suppression and eff_mode != "raw" and len(audio) >= 2048 and raw_rms > 1e-5
        if should_denoise and (eff_mode == "noisy" or snr_db < 18.0):
            prop = 0.72 if eff_mode == "noisy" else 0.45
            try:
                y_noise = (
                    self._noise_profile
                    if (self._noise_profile is not None and len(self._noise_profile) >= 1024)
                    else None
                )
                processed = nr.reduce_noise(
                    y=audio,
                    sr=SAMPLE_RATE,
                    y_noise=y_noise,
                    stationary=(y_noise is not None),
                    prop_decrease=prop,
                    n_fft=512,
                ).astype(np.float32)
                processed = np.nan_to_num(processed, nan=0.0, posinf=1.0, neginf=-1.0)
            except Exception as exc:
                logger.debug("Noise suppression fallback: %s", exc)
                processed = audio

        if normalize and eff_mode != "raw":
            proc_rms = float(np.sqrt(np.mean(processed**2) + 1e-12))
            if is_speech and proc_rms > 0.0025:
                max_gain = 3.5 if eff_mode == "noisy" else 2.8
                gain = min(max_gain, 0.085 / proc_rms)
                processed = np.clip(processed * gain, -0.98, 0.98).astype(np.float32)
        else:
            processed = np.clip(processed, -0.98, 0.98).astype(np.float32)

        overlap_score, overlapping_speech = self._estimate_overlap(processed, is_speech, snr_db)
        quality_label = self._classify_quality(clipping_ratio, is_speech, raw_rms, snr_db)

        metrics = AudioMetrics(
            rms=round(raw_rms, 5),
            peak=round(peak, 5),
            snr_db=snr_db,
            noise_floor_db=noise_floor_db,
            clipping_ratio=round(clipping_ratio, 5),
            speech_probability=round(speech_prob, 4),
            is_speech=is_speech,
            overlap_score=overlap_score,
            overlapping_speech=overlapping_speech,
            quality_label=quality_label,
            vad_mode="silero-onnx" if self.vad.is_silero_active else "spectral-energy",
        )
        return processed, metrics

    def process(
        self,
        pcm_float32: np.ndarray,
        *,
        noise_suppression: bool = True,
        normalize: bool = True,
        mode: PreprocessingMode | None = None,
    ) -> tuple[np.ndarray, AudioMetrics]:
        """Backward-compatible alias processing a clip cleanly via process_window."""
        return self.process_window(
            pcm_float32,
            noise_suppression=noise_suppression,
            mode=mode,
            normalize=normalize,
        )

    @staticmethod
    def _classify_quality(clipping_ratio: float, is_speech: bool, raw_rms: float, snr_db: float) -> str:
        if clipping_ratio > 0.02:
            return "clipping"
        if not is_speech and raw_rms < 0.005:
            return "silent"
        if snr_db < 6.0:
            return "noisy"
        if snr_db < 14.0:
            return "fair"
        return "good"

    @staticmethod
    def _empty_metrics() -> AudioMetrics:
        return AudioMetrics(
            rms=0.0,
            peak=0.0,
            snr_db=0.0,
            noise_floor_db=-80.0,
            clipping_ratio=0.0,
            speech_probability=0.0,
            is_speech=False,
            overlap_score=0.0,
            overlapping_speech=False,
            quality_label="silent",
            vad_mode="none",
        )
