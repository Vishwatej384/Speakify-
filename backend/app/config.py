"""Application configuration and dynamic hardware detection."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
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
    """Detected host hardware and verified cross-platform inference capabilities."""

    os_name: str
    os_version: str
    architecture: str
    cpu_brand: str
    cpu_vendor: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_gb: float
    ram_available_gb: float
    free_disk_gb: float
    is_apple_silicon: bool
    gpu_vendor: str
    gpu_name: str
    gpu_vram_gb: float
    mlx_available: bool
    cuda_available: bool
    whisper_cpp_available: bool
    acceleration_verified: bool
    available_backends: list[str]
    installed_models: list[str]
    recommended_backend: Literal["mlx", "faster-whisper", "whisper.cpp"]
    recommended_model: str
    recommended_compute_type: str
    ollama_installed: bool
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _detect_cpu_brand() -> str:
    system = platform.system()
    if system == "Darwin":
        try:
            out = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=2
            ).strip()
            if out:
                return out
        except Exception:
            pass
    elif system == "Linux":
        try:
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name") and ":" in line:
                    return line.split(":", 1)[1].strip()
        except Exception:
            pass
    elif system == "Windows":
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
                text=True,
                timeout=3,
            ).strip()
            if out:
                return out.splitlines()[0].strip()
        except Exception:
            pass
    return platform.processor() or platform.machine() or "Generic CPU"


def _infer_cpu_vendor(cpu_brand: str, arch: str) -> str:
    lower = cpu_brand.lower()
    if "apple" in lower or (platform.system() == "Darwin" and arch == "arm64"):
        return "Apple"
    if "intel" in lower:
        return "Intel"
    if "amd" in lower or "ryzen" in lower or "epyc" in lower:
        return "AMD"
    if "arm" in arch.lower() or "aarch64" in arch.lower():
        return "ARM"
    return "x86_64"


def _check_mlx_available() -> bool:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return False
    try:
        import mlx.core as mx
        import mlx_whisper  # noqa: F401

        # Verify actual small Metal compute execution cleanly
        val = float((mx.array([1.0, 2.0]) + mx.array([3.0, 4.0])).sum().item())
        return abs(val - 10.0) < 1e-4
    except Exception:
        return False


def _detect_cuda_gpu() -> tuple[bool, str, float]:
    """Detect & verify NVIDIA CUDA execution capability without trusting import alone."""
    try:
        import torch

        if not torch.cuda.is_available():
            return False, "", 0.0
        name = str(torch.cuda.get_device_name(0))
        props = torch.cuda.get_device_properties(0)
        vram_gb = round(float(props.total_memory) / (1024**3), 2)
        # Verify real small tensor computation on device 0
        t = torch.ones(4, device="cuda") + torch.ones(4, device="cuda")
        if float(t.sum().item()) == 8.0:
            return True, name, vram_gb
    except Exception:
        pass
    return False, "", 0.0


def _detect_non_cuda_gpu(os_name: str, is_apple_silicon: bool, cpu_vendor: str) -> tuple[str, str]:
    if is_apple_silicon:
        return "Apple", "Apple Silicon Integrated GPU (Metal Unified Memory)"
    if os_name == "Windows":
        try:
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join '; '",
                ],
                text=True,
                timeout=3,
            ).strip()
            if out:
                lower = out.lower()
                vendor = "AMD" if "amd" in lower or "radeon" in lower else ("Intel" if "intel" in lower else "Integrated")
                return vendor, out
        except Exception:
            pass
    elif os_name == "Linux" and shutil.which("lspci"):
        try:
            out = subprocess.check_output(["lspci"], text=True, timeout=2)
            for line in out.splitlines():
                if "VGA compatible controller" in line or "3D controller" in line:
                    desc = line.split(":", 2)[-1].strip()
                    lower = desc.lower()
                    vendor = "AMD" if "amd" in lower or "radeon" in lower else ("Intel" if "intel" in lower else "GPU")
                    return vendor, desc
        except Exception:
            pass
    return (f"{cpu_vendor} Integrated" if cpu_vendor in ("Intel", "AMD") else "CPU-Only"), "Integrated / Software"


def _check_whisper_cpp_available() -> bool:
    try:
        import pywhispercpp  # noqa: F401
        return True
    except Exception:
        return bool(shutil.which("whisper-cli") or shutil.which("whisper-cpp"))


def _scan_installed_models() -> list[str]:
    """Scan local HuggingFace cache for downloaded Whisper/Speakify model directories cleanly."""
    found: set[str] = set()
    hf_hub = Path.home() / ".cache" / "huggingface" / "hub"
    if hf_hub.exists():
        for entry in hf_hub.iterdir():
            name = entry.name.lower()
            if name.startswith("models--") and "whisper" in name:
                short = name.replace("models--", "").replace("--", "/")
                found.add(short)
    return sorted(found)


def _check_ollama_installed() -> bool:
    if shutil.which("ollama"):
        return True
    for candidate in ("/usr/local/bin/ollama", "/opt/homebrew/bin/ollama"):
        if os.path.exists(candidate):
            return True
    return False


@lru_cache(maxsize=1)
def detect_hardware() -> HardwareProfile:
    """Detect local hardware capabilities across Windows/macOS/Linux and choose verified defaults."""
    os_name = platform.system()
    os_version = platform.mac_ver()[0] if os_name == "Darwin" else platform.release()
    arch = platform.machine()
    cpu_brand = _detect_cpu_brand()
    cpu_vendor = _infer_cpu_vendor(cpu_brand, arch)
    cores_phys = psutil.cpu_count(logical=False) or 2
    cores_log = psutil.cpu_count(logical=True) or 4
    vm = psutil.virtual_memory()
    ram_gb = round(vm.total / (1024**3), 2)
    ram_avail_gb = round(vm.available / (1024**3), 2)
    disk_usage = shutil.disk_usage(str(ROOT_DIR))
    free_disk_gb = round(disk_usage.free / (1024**3), 2)

    is_apple_silicon = os_name == "Darwin" and arch == "arm64"
    mlx_ok = _check_mlx_available()
    cuda_ok, cuda_name, cuda_vram = _detect_cuda_gpu()
    wcpp_ok = _check_whisper_cpp_available()
    installed_models = _scan_installed_models()

    if cuda_ok:
        gpu_vendor, gpu_name, gpu_vram = "NVIDIA", cuda_name, cuda_vram
    else:
        gpu_vendor, gpu_name = _detect_non_cuda_gpu(os_name, is_apple_silicon, cpu_vendor)
        gpu_vram = ram_gb if is_apple_silicon else 0.0

    backends_list: list[str] = ["faster-whisper-cpu"]
    if mlx_ok:
        backends_list.insert(0, "mlx")
    if cuda_ok:
        backends_list.insert(0, "faster-whisper-cuda")
    if wcpp_ok:
        backends_list.append("whisper.cpp")

    notes: list[str] = []
    if mlx_ok:
        backend: Literal["mlx", "faster-whisper", "whisper.cpp"] = "mlx"
        compute_type = "float16"
        model = "small" if ram_gb >= 12 else "base"
        accel_verified = True
        notes.append("Apple Silicon Metal GPU computation verified via MLX.")
    elif cuda_ok:
        backend = "faster-whisper"
        compute_type = "float16" if cuda_vram >= 4.0 else "int8_float16"
        model = "small" if cuda_vram >= 4.0 else "base"
        accel_verified = True
        notes.append(f"NVIDIA CUDA verified ({cuda_name}, {cuda_vram} GB VRAM).")
    else:
        backend = "faster-whisper"
        compute_type = "int8"
        if ram_gb >= 12 and cores_phys >= 4:
            model = "small"
        elif ram_gb >= 6:
            model = "base"
        else:
            model = "tiny"
        accel_verified = False
        notes.append("Using universal cross-platform CPU int8 inference (no dedicated GPU required).")

    return HardwareProfile(
        os_name=os_name,
        os_version=os_version,
        architecture=arch,
        cpu_brand=cpu_brand,
        cpu_vendor=cpu_vendor,
        cpu_cores_physical=cores_phys,
        cpu_cores_logical=cores_log,
        ram_total_gb=ram_gb,
        ram_available_gb=ram_avail_gb,
        free_disk_gb=free_disk_gb,
        is_apple_silicon=is_apple_silicon,
        gpu_vendor=gpu_vendor,
        gpu_name=gpu_name,
        gpu_vram_gb=gpu_vram,
        mlx_available=mlx_ok,
        cuda_available=cuda_ok,
        whisper_cpp_available=wcpp_ok,
        acceleration_verified=accel_verified,
        available_backends=backends_list,
        installed_models=installed_models,
        recommended_backend=backend,
        recommended_model=model,
        recommended_compute_type=compute_type,
        ollama_installed=_check_ollama_installed(),
        notes=notes,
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
    deployment_mode: Literal["local", "hosted", "demo"] = "local"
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
