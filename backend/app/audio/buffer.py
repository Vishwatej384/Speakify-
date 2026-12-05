"""Bounded audio queue with backpressure, dropped-sample telemetry, and optional consented WAV recording."""

from __future__ import annotations

import asyncio
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class AudioChunk:
    """Incoming PCM audio chunk with monotonic session timeline metadata."""

    samples: np.ndarray  # float32 16kHz mono
    start_time: float
    end_time: float
    received_monotonic: float


class BoundedAudioQueue:
    """Bounded async queue preventing unbounded memory growth while reporting delayed-processing backpressure."""

    def __init__(self, maxsize: int = 64) -> None:
        self.maxsize = maxsize
        self._queue: asyncio.Queue[AudioChunk | None] = asyncio.Queue(maxsize=maxsize)
        self.total_enqueued: int = 0
        self.total_processed: int = 0
        self.dropped_chunks: int = 0
        self.dropped_samples: int = 0
        self.max_depth_seen: int = 0

    @property
    def depth(self) -> int:
        return self._queue.qsize()

    @property
    def is_delayed(self) -> bool:
        return self.depth >= max(4, int(self.maxsize * 0.25))

    def push_nowait(self, chunk: AudioChunk) -> bool:
        """Enqueue a chunk; if full, drop oldest chunk with explicit counter update and return False."""
        dropped = False
        if self._queue.full():
            try:
                old = self._queue.get_nowait()
                if old is None:
                    self._queue.put_nowait(None)
                    return False
                self.dropped_chunks += 1
                self.dropped_samples += int(old.samples.size)
                dropped = True
            except asyncio.QueueEmpty:
                pass
        self._queue.put_nowait(chunk)
        self.total_enqueued += 1
        if self._queue.qsize() > self.max_depth_seen:
            self.max_depth_seen = self._queue.qsize()
        return not dropped

    async def get(self) -> AudioChunk | None:
        item = await self._queue.get()
        if item is not None:
            self.total_processed += 1
        return item

    async def close(self) -> None:
        while self._queue.full():
            try:
                old = self._queue.get_nowait()
                if old is not None:
                    self.dropped_chunks += 1
                    self.dropped_samples += int(old.samples.size)
            except asyncio.QueueEmpty:
                break
        await self._queue.put(None)

    def stats(self) -> dict:
        return {
            "queue_depth": self.depth,
            "maxsize": self.maxsize,
            "max_depth_seen": self.max_depth_seen,
            "total_enqueued": self.total_enqueued,
            "total_processed": self.total_processed,
            "dropped_chunks": self.dropped_chunks,
            "dropped_samples": self.dropped_samples,
            "delayed_processing": self.is_delayed,
        }


class ConsentedWavWriter:
    """Writes 16kHz 16-bit mono WAV audio ONLY when explicit user consent is granted."""

    def __init__(self, output_path: Path, sample_rate: int = 16000) -> None:
        self.output_path = output_path
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._wf = wave.open(str(output_path), "wb")
        self._wf.setnchannels(1)
        self._wf.setsampwidth(2)
        self._wf.setframerate(sample_rate)
        self._closed = False

    def write(self, samples_float32: np.ndarray) -> None:
        if self._closed or samples_float32.size == 0:
            return
        pcm16 = np.clip(samples_float32 * 32767.0, -32768, 32767).astype(np.int16)
        self._wf.writeframes(pcm16.tobytes())

    def close(self) -> None:
        if not self._closed:
            self._wf.close()
            self._closed = True
