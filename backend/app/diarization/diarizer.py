"""Online acoustic speaker diarization using spectral-cepstral embeddings and cosine clustering."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.fft import dct

from app.audio.preprocessing import SAMPLE_RATE

SPEAKER_COLORS = [
    "#8B5CF6",  # Electric Violet
    "#06B6D4",  # Cyan
    "#10B981",  # Emerald
    "#F59E0B",  # Amber
    "#EC4899",  # Pink
    "#3B82F6",  # Blue
    "#F97316",  # Orange
    "#14B8A6",  # Teal
]


@dataclass
class DiarizationAttribution:
    """Speaker attribution decision for a speech segment."""

    speaker_label: str
    speaker_uncertain: bool
    similarity: float
    color_hex: str


def extract_speaker_embedding(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray | None:
    """Compute a pitch-and-cepstral speaker voiceprint (F0 + normalized MFCCs 2..14 + spectral shape)."""
    if audio.size < 3200:  # < 0.2s too short for reliable voiceprint
        return None

    frame_len = 512
    hop = 256
    frames: list[np.ndarray] = []
    f0_estimates: list[float] = []
    min_lag, max_lag = int(sample_rate / 360), int(sample_rate / 75)

    for i in range(0, len(audio) - frame_len + 1, hop):
        frame = audio[i : i + frame_len]
        if float(np.sqrt(np.mean(frame**2))) > 0.015:
            frames.append(frame * np.hanning(frame_len))
            fz = frame - np.mean(frame)
            ac = np.correlate(fz, fz, mode="full")[frame_len - 1 :]
            if ac[0] > 1e-8:
                seg = (ac / ac[0])[min_lag:max_lag]
                best = int(np.argmax(seg))
                if float(seg[best]) > 0.35:
                    f0_estimates.append(sample_rate / (min_lag + best))

    if len(frames) < 3:
        return None

    mat = np.stack(frames, axis=0)
    spec = np.abs(np.fft.rfft(mat, axis=1)) + 1e-8
    power = spec**2

    freqs = np.fft.rfftfreq(frame_len, d=1.0 / sample_rate)
    mel_edges = np.linspace(
        2595.0 * np.log10(1.0 + 80.0 / 700.0),
        2595.0 * np.log10(1.0 + 7600.0 / 700.0),
        22,
    )
    hz_edges = 700.0 * (10.0 ** (mel_edges / 2595.0) - 1.0)
    fb_energies = np.zeros((mat.shape[0], 20), dtype=np.float32)
    for b in range(20):
        mask = (freqs >= hz_edges[b]) & (freqs <= hz_edges[b + 1])
        if np.any(mask):
            fb_energies[:, b] = np.log(np.mean(power[:, mask], axis=1) + 1e-8)

    # Skip c0 and c1 (channel spectral tilt) so higher vocal-tract MFCCs 2..14 dominate
    mfcc = dct(fb_energies, type=2, axis=1, norm="ortho")[:, 2:14]
    mfcc_mean = np.mean(mfcc, axis=0)
    mfcc_std = np.std(mfcc, axis=0) * 0.4

    # Centered log-F0 provides strong male/female/speaker pitch separation
    f0_med = float(np.median(f0_estimates)) if f0_estimates else 150.0
    f0_feat = (np.log2(max(70.0, f0_med) / 145.0)) * 4.5
    f0_spread = (float(np.std(f0_estimates)) / 50.0) if len(f0_estimates) >= 3 else 0.3

    centroid = (float(np.mean(np.sum(spec * freqs, axis=1) / np.sum(spec, axis=1))) - 1500.0) / 800.0
    low_high_ratio = float(
        np.mean(np.sum(power[:, freqs < 500], axis=1))
        / (np.mean(np.sum(power[:, freqs >= 500], axis=1)) + 1e-8)
    )

    emb = np.concatenate(
        [mfcc_mean, mfcc_std, [f0_feat, f0_spread, centroid, min(3.0, low_high_ratio)]]
    ).astype(np.float32)
    norm = float(np.linalg.norm(emb))
    if norm < 1e-6:
        return None
    return emb / norm


class OnlineSpeakerDiarizer:
    """Maintains running speaker centroids per session without fabricating real names."""

    def __init__(self, similarity_threshold: float = 0.78, max_speakers: int = 8) -> None:
        self.similarity_threshold = similarity_threshold
        self.max_speakers = max_speakers
        self._centroids: dict[str, np.ndarray] = {}
        self._counts: dict[str, int] = {}
        self._last_speaker: str = "Speaker 1"

    def reset(self) -> None:
        self._centroids.clear()
        self._counts.clear()
        self._last_speaker = "Speaker 1"

    def color_for(self, speaker_label: str) -> str:
        if speaker_label == "Speaker unclear":
            return "#64748B"
        try:
            idx = int(speaker_label.split()[-1]) - 1
            return SPEAKER_COLORS[idx % len(SPEAKER_COLORS)]
        except Exception:
            return SPEAKER_COLORS[0]

    def assign_speaker(
        self,
        audio: np.ndarray,
        *,
        overlapping_speech: bool = False,
        enabled: bool = True,
    ) -> DiarizationAttribution:
        """Assign Speaker 1..N or Speaker unclear to an audio segment."""
        if not enabled:
            return DiarizationAttribution(
                speaker_label="Speaker 1",
                speaker_uncertain=False,
                similarity=1.0,
                color_hex=self.color_for("Speaker 1"),
            )

        if overlapping_speech:
            return DiarizationAttribution(
                speaker_label="Speaker unclear",
                speaker_uncertain=True,
                similarity=0.0,
                color_hex=self.color_for("Speaker unclear"),
            )

        if audio.size < int(0.65 * SAMPLE_RATE) or float(np.sqrt(np.mean(audio**2))) < 0.01:
            # Avoid creating spurious speaker profiles on short <0.65s interjections or quiet noise bursts
            return DiarizationAttribution(
                speaker_label=self._last_speaker,
                speaker_uncertain=True,
                similarity=0.0,
                color_hex=self.color_for(self._last_speaker),
            )

        emb = extract_speaker_embedding(audio)
        if emb is None:
            return DiarizationAttribution(
                speaker_label=self._last_speaker,
                speaker_uncertain=True,
                similarity=0.0,
                color_hex=self.color_for(self._last_speaker),
            )

        if not self._centroids:
            label = "Speaker 1"
            self._centroids[label] = emb
            self._counts[label] = 1
            self._last_speaker = label
            return DiarizationAttribution(
                speaker_label=label,
                speaker_uncertain=False,
                similarity=1.0,
                color_hex=self.color_for(label),
            )

        best_label = ""
        best_sim = -1.0
        second_sim = -1.0
        for label, centroid in self._centroids.items():
            sim = float(np.dot(emb, centroid))
            if sim > best_sim:
                second_sim = best_sim
                best_sim = sim
                best_label = label
            elif sim > second_sim:
                second_sim = sim

        if best_sim >= self.similarity_threshold:
            # Update running centroid with EMA
            n = self._counts[best_label]
            alpha = max(0.08, 1.0 / (n + 1))
            updated = (1.0 - alpha) * self._centroids[best_label] + alpha * emb
            updated /= float(np.linalg.norm(updated) + 1e-8)
            self._centroids[best_label] = updated
            self._counts[best_label] = n + 1
            self._last_speaker = best_label
            margin_uncertain = second_sim > 0 and (best_sim - second_sim) < 0.04
            return DiarizationAttribution(
                speaker_label=best_label,
                speaker_uncertain=margin_uncertain,
                similarity=round(best_sim, 3),
                color_hex=self.color_for(best_label),
            )

        if len(self._centroids) < self.max_speakers:
            new_label = f"Speaker {len(self._centroids) + 1}"
            self._centroids[new_label] = emb
            self._counts[new_label] = 1
            self._last_speaker = new_label
            return DiarizationAttribution(
                speaker_label=new_label,
                speaker_uncertain=False,
                similarity=round(best_sim, 3),
                color_hex=self.color_for(new_label),
            )

        # Max speakers reached and low similarity -> uncertain
        return DiarizationAttribution(
            speaker_label="Speaker unclear",
            speaker_uncertain=True,
            similarity=round(best_sim, 3),
            color_hex=self.color_for("Speaker unclear"),
        )

    def calibrate_speaker(self, speaker_label: str, audio: np.ndarray) -> bool:
        """Register or refine a consented speaker centroid from a clean voice calibration sample."""
        emb = extract_speaker_embedding(audio)
        if emb is None:
            return False
        if speaker_label in self._centroids:
            merged = 0.5 * self._centroids[speaker_label] + 0.5 * emb
            norm = float(np.linalg.norm(merged) + 1e-8)
            self._centroids[speaker_label] = merged / norm
            self._counts[speaker_label] = self._counts.get(speaker_label, 1) + 1
        else:
            self._centroids[speaker_label] = emb
            self._counts[speaker_label] = 1
        self._last_speaker = speaker_label
        return True


def compute_speaker_stats(segments: list[dict]) -> list[dict]:
    """Compute per-speaker speaking time, turn counts, share %, overlaps, and language mix."""
    stats: dict[str, dict] = {}
    total_dur = 0.0
    for seg in segments:
        label = str(seg.get("speaker_label") or "Speaker 1")
        dur = max(0.0, float(seg.get("end_time", 0.0)) - float(seg.get("start_time", 0.0)))
        if dur == 0.0:
            dur = 1.0
        total_dur += dur
        entry = stats.setdefault(
            label,
            {
                "speaker_label": label,
                "turns": 0,
                "speaking_sec": 0.0,
                "overlap_turns": 0,
                "languages": {},
            },
        )
        entry["turns"] += 1
        entry["speaking_sec"] += dur
        if seg.get("overlapping_speech"):
            entry["overlap_turns"] += 1
        lang = str(seg.get("language") or "en")
        entry["languages"][lang] = entry["languages"].get(lang, 0) + 1

    out: list[dict] = []
    for entry in stats.values():
        sec = round(entry["speaking_sec"], 2)
        out.append(
            {
                **entry,
                "speaking_sec": sec,
                "share_percent": round(100.0 * sec / max(total_dur, 0.01), 1),
            }
        )
    out.sort(key=lambda item: item["speaking_sec"], reverse=True)
    return out
