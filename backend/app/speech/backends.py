"""Unified ASR Backend Abstraction supporting MLX, Faster-Whisper (CPU/CUDA), Whisper.cpp, and Indic evaluation metadata."""

from __future__ import annotations

import logging
import shutil
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np
import psutil

logger = logging.getLogger(__name__)

MLX_MODEL_MAP = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3-turbo-q4": "mlx-community/whisper-large-v3-turbo-q4",
}

INDIC_ASR_CATALOG = [
    {
        "id": "ai4bharat/indicwhisper",
        "license": "MIT",
        "languages": ["te", "hi", "ta", "kn", "ml", "bn", "mr", "gu", "pa"],
        "notes": "Open-source Whisper fine-tuned on Indian speech (Vistaar). Compatible when converted to CTranslate2/GGML; standard large-v3-turbo currently handles mixed Telugu-English code-switching better in single pass.",
    },
    {
        "id": "ai4bharat/indic-conformer-600m-multilingual",
        "license": "MIT",
        "languages": ["te", "hi", "ta", "kn", "ml", "en"],
        "notes": "Requires heavy NeMo toolkit (~600M params, GPU oriented) and explicit per-language CTC/RNNT heads; not ideal for lightweight cross-platform laptops without CUDA.",
    },
]


@dataclass
class RawASRDecode:
    """Normalized low-level backend output returned identically by every ASR engine."""

    text: str
    detected_language: str
    language_probability: float
    language_probs: dict[str, float] | None
    words: list[dict]
    avg_logprob: float
    no_speech_prob: float
    inference_ms: float
    backend_id: str
    model_id: str
    fallback_triggered: bool = False
    warnings: list[str] = field(default_factory=list)


class BaseASRBackend(ABC):
    """Common interface implemented by all hardware/ASR backends."""

    backend_id: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this backend can execute on current hardware."""

    @abstractmethod
    def detect_languages(self, audio: np.ndarray, model_size: str) -> dict[str, float] | None:
        """Return 99-language probability dictionary when supported."""

    @abstractmethod
    def decode(
        self,
        audio: np.ndarray,
        *,
        model_size: str,
        language: str | None,
        beam_size: int,
        initial_prompt: str | None,
        condition_on_previous: bool,
    ) -> RawASRDecode:
        """Run single inference pass (always task='transcribe') and return RawASRDecode."""


class MLXWhisperBackend(BaseASRBackend):
    """Apple Silicon Metal GPU backend using mlx-whisper."""

    backend_id = "mlx"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.loaded_model: str = ""

    def is_available(self) -> bool:
        try:
            import mlx.core as mx
            import mlx_whisper  # noqa: F401

            return float((mx.array([1.0]) + mx.array([2.0])).item()) == 3.0
        except Exception:
            return False

    def _repo(self, model_size: str) -> str:
        return MLX_MODEL_MAP.get(model_size, f"mlx-community/whisper-{model_size}-mlx")

    def detect_languages(self, audio: np.ndarray, model_size: str) -> dict[str, float] | None:
        try:
            import mlx.core as mx
            from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
            from mlx_whisper.decoding import detect_language as mlx_detect_language
            from mlx_whisper.transcribe import ModelHolder

            repo = self._repo(model_size)
            with self._lock:
                model = ModelHolder.get_model(repo, mx.float16)
                self.loaded_model = repo
                mel = log_mel_spectrogram(
                    audio.astype(np.float32), n_mels=model.dims.n_mels, padding=N_SAMPLES
                )
                mel_seg = pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16)
                _, probs_dict = mlx_detect_language(model, mel_seg)
            return {str(k): float(v) for k, v in probs_dict.items()}
        except Exception as exc:
            logger.debug("MLX detect_languages failed: %s", exc)
            return None

    def decode(
        self,
        audio: np.ndarray,
        *,
        model_size: str,
        language: str | None,
        beam_size: int,  # noqa: ARG002
        initial_prompt: str | None,
        condition_on_previous: bool,
    ) -> RawASRDecode:
        import mlx_whisper

        t0 = time.perf_counter()
        repo = self._repo(model_size)
        with self._lock:
            result = mlx_whisper.transcribe(
                audio.astype(np.float32),
                path_or_hf_repo=repo,
                task="transcribe",
                language=language,
                word_timestamps=True,
                condition_on_previous_text=condition_on_previous,
                compression_ratio_threshold=2.2,
                logprob_threshold=-1.0,
                no_speech_threshold=0.6,
                initial_prompt=initial_prompt,
            )
            self.loaded_model = repo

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

        mean_lp = sum(logprobs) / len(logprobs) if logprobs else -0.6
        mean_nsp = sum(no_speech_probs) / len(no_speech_probs) if no_speech_probs else 0.1
        raw_lang = str(result.get("language", language or "en"))
        return RawASRDecode(
            text=str(result.get("text", "")).strip(),
            detected_language=raw_lang,
            language_probability=0.88 if language else 0.82,
            language_probs=None,
            words=words_out,
            avg_logprob=mean_lp,
            no_speech_prob=mean_nsp,
            inference_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            backend_id="mlx",
            model_id=model_size,
        )


class FasterWhisperBackend(BaseASRBackend):
    """Cross-platform CTranslate2 backend supporting NVIDIA CUDA with verified automatic CPU int8 fallback."""

    def __init__(self, device: str = "cpu", compute_type: str = "int8") -> None:
        self._lock = threading.Lock()
        self.device = device
        self.compute_type = compute_type
        self.backend_id = f"faster-whisper-{device}" if device == "cuda" else "faster-whisper"
        self._models: dict[tuple[str, str], object] = {}
        self.fallback_triggered = False

    def is_available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:
            return False

    def _get_model(self, model_size: str):
        from faster_whisper import WhisperModel

        eff_model = "large-v3-turbo" if model_size == "large-v3-turbo-q4" else model_size
        key = (eff_model, self.device)
        if key in self._models:
            return self._models[key]

        threads = max(2, min(8, psutil.cpu_count(logical=False) or 4))
        try:
            m = WhisperModel(
                eff_model,
                device=self.device,
                compute_type=self.compute_type,
                cpu_threads=threads,
            )
            self._models[key] = m
            return m
        except Exception as exc:
            if self.device != "cpu":
                logger.warning(
                    "Faster-Whisper GPU ('%s') initialization failed (%s); falling back to CPU int8.",
                    self.device,
                    exc,
                )
                self.device = "cpu"
                self.compute_type = "int8"
                self.backend_id = "faster-whisper"
                self.fallback_triggered = True
                m = WhisperModel(eff_model, device="cpu", compute_type="int8", cpu_threads=threads)
                self._models[(eff_model, "cpu")] = m
                return m
            raise

    def detect_languages(self, audio: np.ndarray, model_size: str) -> dict[str, float] | None:
        try:
            with self._lock:
                model = self._get_model(model_size)
                _, _, all_probs = model.detect_language(audio=audio.astype(np.float32))
            return {str(code): float(prob) for code, prob in all_probs}
        except Exception as exc:
            logger.debug("Faster-Whisper detect_languages failed: %s", exc)
            return None

    def decode(
        self,
        audio: np.ndarray,
        *,
        model_size: str,
        language: str | None,
        beam_size: int,
        initial_prompt: str | None,
        condition_on_previous: bool,
    ) -> RawASRDecode:
        t0 = time.perf_counter()
        with self._lock:
            model = self._get_model(model_size)
            try:
                segments_iter, info = model.transcribe(
                    audio.astype(np.float32),
                    task="transcribe",
                    language=language,
                    beam_size=beam_size,
                    word_timestamps=True,
                    vad_filter=False,
                    condition_on_previous_text=condition_on_previous,
                    compression_ratio_threshold=2.2,
                    log_prob_threshold=-1.0,
                    no_speech_threshold=0.6,
                    repetition_penalty=1.1,
                    no_repeat_ngram_size=3,
                    initial_prompt=initial_prompt,
                )
                segments = list(segments_iter)
            except Exception as exc:
                if self.device != "cpu":
                    logger.warning("CUDA inference error (%s); retrying cleanly on CPU int8.", exc)
                    self.device = "cpu"
                    self.compute_type = "int8"
                    self.backend_id = "faster-whisper"
                    self.fallback_triggered = True
                    model = self._get_model(model_size)
                    segments_iter, info = model.transcribe(
                        audio.astype(np.float32),
                        task="transcribe",
                        language=language,
                        beam_size=beam_size,
                        word_timestamps=True,
                        vad_filter=False,
                        condition_on_previous_text=condition_on_previous,
                        initial_prompt=initial_prompt,
                    )
                    segments = list(segments_iter)
                else:
                    raise

        texts: list[str] = []
        words_out: list[dict] = []
        logprobs: list[float] = []
        no_speech_probs: list[float] = []
        for seg in segments:
            seg_text = seg.text.strip()
            if seg_text:
                texts.append(seg_text)
            logprobs.append(float(getattr(seg, "avg_logprob", -0.5)))
            no_speech_probs.append(float(getattr(seg, "no_speech_prob", 0.0)))
            for w in getattr(seg, "words", None) or []:
                words_out.append(
                    {
                        "word": w.word,
                        "start": round(float(w.start), 3),
                        "end": round(float(w.end), 3),
                        "probability": round(float(w.probability), 3),
                    }
                )

        mean_lp = sum(logprobs) / len(logprobs) if logprobs else -1.2
        mean_nsp = sum(no_speech_probs) / len(no_speech_probs) if no_speech_probs else 0.2
        raw_lang = getattr(info, "language", None) or language or "en"
        raw_prob = float(getattr(info, "language_probability", 0.75))

        return RawASRDecode(
            text=" ".join(texts).strip(),
            detected_language=str(raw_lang),
            language_probability=raw_prob,
            language_probs=None,
            words=words_out,
            avg_logprob=mean_lp,
            no_speech_prob=mean_nsp,
            inference_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            backend_id=self.backend_id,
            model_id=model_size,
            fallback_triggered=self.fallback_triggered,
        )


class WhisperCppBackend(BaseASRBackend):
    """Optional lightweight cross-platform whisper.cpp (GGML) backend via pywhispercpp."""

    backend_id = "whisper.cpp"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._models: dict[str, object] = {}

    def is_available(self) -> bool:
        try:
            import pywhispercpp.model  # noqa: F401
            return True
        except Exception:
            return bool(shutil.which("whisper-cli") or shutil.which("whisper-cpp"))

    def detect_languages(self, audio: np.ndarray, model_size: str) -> dict[str, float] | None:  # noqa: ARG002
        return None

    def decode(
        self,
        audio: np.ndarray,
        *,
        model_size: str,
        language: str | None,
        beam_size: int,  # noqa: ARG002
        initial_prompt: str | None,
        condition_on_previous: bool,  # noqa: ARG002
    ) -> RawASRDecode:
        t0 = time.perf_counter()
        try:
            from pywhispercpp.model import Model as WCppModel

            with self._lock:
                m = self._models.get(model_size)
                if m is None:
                    threads = max(2, min(8, psutil.cpu_count(logical=False) or 4))
                    m = WCppModel(model_size, n_threads=threads)
                    self._models[model_size] = m
                kwargs = {"language": language} if language else {}
                if initial_prompt:
                    kwargs["initial_prompt"] = initial_prompt
                segs = m.transcribe(audio.astype(np.float32), **kwargs)

            texts = [str(getattr(s, "text", "")).strip() for s in segs if getattr(s, "text", "").strip()]
            return RawASRDecode(
                text=" ".join(texts).strip(),
                detected_language=language or "en",
                language_probability=0.8,
                language_probs=None,
                words=[],
                avg_logprob=-0.45,
                no_speech_prob=0.1,
                inference_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                backend_id="whisper.cpp",
                model_id=model_size,
            )
        except Exception as exc:
            raise RuntimeError(f"whisper.cpp backend execution failed: {exc}") from exc
