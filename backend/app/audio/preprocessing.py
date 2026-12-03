"""Audio preprocessing pipeline: DC removal, high-pass, noise suppression, Silero VAD, SNR & overlap detection."""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass

import noisereduce as nr
import numpy as np
from scipy import signal

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000


@dataclass
class AudioMetrics:
    """Measured acoustic quality and speech activity telemetry for an audio chunk."""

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

    def to_dict(self) -> dict:
        return asdict(self)


class SileroVADDetector:
    """Thread-safe Silero VAD wrapper with energy-based fallback."""

    def __init__(self, threshold: float = 0.45) -> None:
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

    @property
    def is_silero_active(self) -> bool:
        self._ensure_loaded()
        return self._using_silero

    def speech_probability(self, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> float:
        """Return max speech probability in [0.0, 1.0] across 512-sample windows."""
        if audio.size == 0:
            return 0.0

        self._ensure_loaded()
        if self._model is not None:
            try:
                import torch

                win = 512 if sample_rate == 16000 else 256
                probs: list[float] = []
                # Reset recurrent state for independent chunk evaluation if needed
                if hasattr(self._model, "reset_states"):
                    self._model.reset_states()
                for idx in range(0, len(audio) - win + 1, win):
                    frame = torch.from_numpy(audio[idx : idx + win].astype(np.float32))
                    prob = float(self._model(frame, sample_rate).item())
                    probs.append(prob)
                if probs:
                    return float(max(probs))
            except Exception as exc:
                logger.debug("Silero inference fallback triggered: %s", exc)

        # Spectral speech-band (300Hz-3400Hz) energy ratio fallback
        rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
        if rms < 0.004:
            return 0.05
        freqs = np.fft.rfftfreq(len(audio), d=1.0 / sample_rate)
        mag = np.abs(np.fft.rfft(audio))
        speech_band = (freqs >= 300) & (freqs <= 3400)
        total_energy = float(np.sum(mag**2) + 1e-12)
        band_ratio = float(np.sum(mag[speech_band] ** 2) / total_energy)
        score = min(1.0, max(0.0, (rms * 14.0) * (0.4 + 0.8 * band_ratio)))
        return round(score, 4)


class AudioPreprocessor:
    """Configurable audio preprocessing pipeline for live & file audio at 16 kHz mono."""

    def __init__(self, vad_threshold: float = 0.45) -> None:
        self.vad = SileroVADDetector(threshold=vad_threshold)
        self._noise_floor_rms: float = 0.005
        self._noise_profile: np.ndarray | None = None
        # 80 Hz 2nd-order Butterworth high-pass removes DC offset, AC hum, and fan rumble
        self._hp_b, self._hp_a = signal.butter(2, 80.0 / (SAMPLE_RATE / 2.0), btype="highpass")

    def reset_noise_profile(self) -> None:
        self._noise_floor_rms = 0.005
        self._noise_profile = None

    def _estimate_overlap(self, audio: np.ndarray, is_speech: bool, snr_db: float) -> tuple[float, bool]:
        """Acoustic detector for simultaneous overlapping speakers.

        Uses periodicity degradation (normalized autocorrelation peak & sidelobe margin),
        voiced-band spectral flatness, and active speech density rather than raw centroid
        variance, avoiding false positives on normal single-speaker fricative transitions.
        """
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

    def process(
        self,
        pcm_float32: np.ndarray,
        *,
        noise_suppression: bool = True,
        normalize: bool = True,
    ) -> tuple[np.ndarray, AudioMetrics]:
        """Preprocess a mono 16kHz float32 audio array and return processed audio + metrics."""
        if pcm_float32.size == 0:
            empty_metrics = AudioMetrics(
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
            )
            return pcm_float32.astype(np.float32), empty_metrics

        audio = pcm_float32.astype(np.float32, copy=True)
        audio = np.nan_to_num(audio, nan=0.0, posinf=1.0, neginf=-1.0)

        # Measure raw peak & clipping before DC removal and filtering
        peak = float(np.max(np.abs(audio)))
        clipping_ratio = float(np.mean(np.abs(audio) >= 0.98))

        audio = audio - float(np.mean(audio))  # DC removal

        if len(audio) >= 16:
            audio = signal.lfilter(self._hp_b, self._hp_a, audio).astype(np.float32)

        raw_rms = float(np.sqrt(np.mean(audio**2) + 1e-12))
        speech_prob = self.vad.speech_probability(audio, SAMPLE_RATE)
        is_speech = speech_prob >= self.vad.threshold

        # Adaptive noise floor tracking during non-speech intervals
        if not is_speech and raw_rms > 1e-5:
            self._noise_floor_rms = 0.85 * self._noise_floor_rms + 0.15 * raw_rms
            if len(audio) >= 2048:
                self._noise_profile = audio[:4096].copy()

        noise_floor_rms = max(self._noise_floor_rms, 1e-5)
        snr_db = float(20.0 * np.log10(max(raw_rms, 1e-6) / noise_floor_rms))
        snr_db = round(max(-10.0, min(45.0, snr_db)), 2)
        noise_floor_db = round(float(20.0 * np.log10(noise_floor_rms)), 2)

        processed = audio
        if noise_suppression and len(audio) >= 1024 and raw_rms > 1e-5:
            try:
                y_noise = self._noise_profile if (self._noise_profile is not None and len(self._noise_profile) >= 1024) else None
                processed = nr.reduce_noise(
                    y=audio,
                    sr=SAMPLE_RATE,
                    y_noise=y_noise,
                    stationary=(y_noise is not None),
                    prop_decrease=0.78,
                    n_fft=512,
                ).astype(np.float32)
                processed = np.nan_to_num(processed, nan=0.0, posinf=1.0, neginf=-1.0)
            except Exception as exc:
                logger.debug("Noise suppression fallback: %s", exc)
                processed = audio

        if normalize:
            proc_rms = float(np.sqrt(np.mean(processed**2) + 1e-12))
            if is_speech and proc_rms > 0.003:
                gain = min(4.0, 0.09 / proc_rms)
                processed = np.clip(processed * gain, -0.99, 0.99).astype(np.float32)

        overlap_score, overlapping_speech = self._estimate_overlap(processed, is_speech, snr_db)

        if clipping_ratio > 0.02:
            quality_label = "clipping"
        elif not is_speech and raw_rms < 0.006:
            quality_label = "silent"
        elif snr_db < 6.0:
            quality_label = "noisy"
        elif snr_db < 14.0:
            quality_label = "fair"
        else:
            quality_label = "good"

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
        )
        return processed, metrics
