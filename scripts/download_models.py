#!/usr/bin/env python3
"""Pre-download local open-source models for offline Speakify execution."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import detect_hardware, get_settings  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Speakify open-source models locally.")
    parser.add_argument("--asr-model", default=None, help="Whisper model size (tiny, base, small, medium)")
    parser.add_argument("--translation", action="store_true", help="Also download NLLB-200 distilled translation model (~2.4GB)")
    parser.add_argument("--embeddings", action="store_true", help="Download all-MiniLM-L6-v2 embedding model (~90MB)")
    args = parser.parse_args()

    hw = detect_hardware()
    settings = get_settings()
    model_size = args.asr_model or settings.asr_model or hw.recommended_model

    print(f"Detected hardware: {hw.cpu_brand} ({hw.architecture}) | RAM: {hw.ram_total_gb} GB")
    print(f"Recommended backend: {hw.recommended_backend} | Target Whisper model: {model_size}")

    print("\n[1/2] Loading Silero VAD...")
    from silero_vad import load_silero_vad

    load_silero_vad(onnx=True)
    print("Silero VAD cached.")

    print(f"\n[2/2] Pre-caching Whisper '{model_size}' for {hw.recommended_backend}...")
    if hw.recommended_backend == "mlx":
        from huggingface_hub import snapshot_download
        from app.speech.transcriber import MLX_MODEL_MAP

        repo = MLX_MODEL_MAP.get(model_size, f"mlx-community/whisper-{model_size}-mlx")
        snapshot_download(repo_id=repo)
        print(f"Downloaded MLX model: {repo}")
    else:
        from faster_whisper import WhisperModel

        WhisperModel(model_size, device="cpu", compute_type=hw.recommended_compute_type)
        print(f"Downloaded faster-whisper model: {model_size}")

    if args.embeddings:
        print(f"\n[Optional] Caching embedding model: {settings.embedding_model}...")
        from sentence_transformers import SentenceTransformer

        SentenceTransformer(settings.embedding_model)
        print("Embedding model cached.")

    if args.translation:
        print("\n[Optional] Caching NLLB-200 distilled 600M translation model...")
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        AutoTokenizer.from_pretrained("facebook/nllb-200-distilled-600M")
        AutoModelForSeq2SeqLM.from_pretrained("facebook/nllb-200-distilled-600M")
        print("Translation model cached.")

    print("\nAll requested models are ready for offline execution.")


if __name__ == "__main__":
    main()
