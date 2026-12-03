"""Application configuration and dynamic hardware detection."""

from __future__ import annotations

import os
import platform
import subprocess
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import psutil
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"


@dataclass
class HardwareProfile:
    """Detected host hardware and recommended inference settings."""

    os_name: str
    os_version: str
    architecture: str
    cpu_brand: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_gb: float
    is_apple_silicon: bool
    mlx_available: bool
    cuda_available: bool
    recommended_backend: Literal["mlx", "faster-whisper"]
    recommended_model: str
    recommended_compute_type: str
    ollama_installed: bool

    def to_dict(self) -> dict:
        return asdict(self)


def _detect_cpu_brand() -> str:
    system = platform.system()
    if system == "Darwin":
        try:
            out = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                text=True,
                timeout=2,
            ).strip()
            if out:
                return out
        except Exception:
            pass
    return platform.processor() or platform.machine()


def _check_mlx_available() -> bool:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return False
    try:
        import mlx.core  # noqa: F401
        import mlx_whisper  # noqa: F401
        return True
    except Exception:
        return False


def _check_cuda_available() -> bool:
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _check_ollama_installed() -> bool:
    for candidate in ("/usr/local/bin/ollama", "/opt/homebrew/bin/ollama"):
        if os.path.exists(candidate):
            return True
    return False


@lru_cache(maxsize=1)
def detect_hardware() -> HardwareProfile:
    """Detect local hardware capabilities and choose optimal defaults."""
    os_name = platform.system()
    os_version = platform.mac_ver()[0] if os_name == "Darwin" else platform.release()
    arch = platform.machine()
    cpu_brand = _detect_cpu_brand()
    cores_phys = psutil.cpu_count(logical=False) or 2
    cores_log = psutil.cpu_count(logical=True) or 4
    ram_gb = round(psutil.virtual_memory().total / (1024**3), 2)

    is_apple_silicon = os_name == "Darwin" and arch == "arm64"
    mlx_ok = _check_mlx_available()
    cuda_ok = _check_cuda_available()

    if mlx_ok:
        backend: Literal["mlx", "faster-whisper"] = "mlx"
        compute_type = "float16"
        # small for ultra-fast <0.45x RTF; large-v3-turbo-q4 available for high-accuracy multilingual
        model = "small" if ram_gb >= 12 else "base"
    elif cuda_ok:
        backend = "faster-whisper"
        compute_type = "float16"
        model = "small"
    else:
        backend = "faster-whisper"
        compute_type = "int8"
        model = "small" if ram_gb >= 12 else "base"

    return HardwareProfile(
        os_name=os_name,
        os_version=os_version,
        architecture=arch,
        cpu_brand=cpu_brand,
        cpu_cores_physical=cores_phys,
        cpu_cores_logical=cores_log,
        ram_total_gb=ram_gb,
        is_apple_silicon=is_apple_silicon,
        mlx_available=mlx_ok,
        cuda_available=cuda_ok,
        recommended_backend=backend,
        recommended_model=model,
        recommended_compute_type=compute_type,
        ollama_installed=_check_ollama_installed(),
    )


class Settings(BaseSettings):
    """Speakify application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="SPEAKIFY_",
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    deployment_mode: Literal["local", "demo"] = "local"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    secret_key: str = "speakify-local-dev-secret-change-in-production"
    access_token_expire_minutes: int = 1440

    database_url: str = f"sqlite+aiosqlite:///{DATA_DIR / 'speakify.db'}"

    asr_backend: str = "auto"  # auto | mlx | faster-whisper
    asr_model: str = "small"
    compute_type: str = "auto"
    max_audio_queue_chunks: int = 64
    vad_threshold: float = 0.45

    translation_enabled: bool = True
    translation_backend: str = "auto"

    embedding_model: str = "intfloat/multilingual-e5-small"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2"

    hf_token: str = ""

    recordings_dir: Path = Field(default=DATA_DIR / "recordings")
    uploads_dir: Path = Field(default=DATA_DIR / "uploads")
    default_retention_days: int = 30
    max_upload_mb: int = 100

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_directories(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.recordings_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    from app.services.security import resolve_effective_secret_key

    settings = Settings()
    settings.ensure_directories()
    settings.secret_key = resolve_effective_secret_key(
        settings.secret_key, settings.env, DATA_DIR
    )
    return settings
