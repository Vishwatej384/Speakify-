"""Phase C V3 tests: universal hardware detection, unified ASR backends, GPU->CPU fallback, and calibration recommender."""

from __future__ import annotations

import uuid

import numpy as np
from fastapi.testclient import TestClient

from app.config import HardwareProfile, detect_hardware
from app.speech.backends import FasterWhisperBackend, RawASRDecode
from app.speech.model_recommender import recommend_model_configuration
from app.speech.transcriber import WhisperEngine


def test_universal_hardware_profile_fields() -> None:
    hw = detect_hardware()
    assert hw.os_name in {"Darwin", "Linux", "Windows"}
    assert hw.cpu_cores_physical >= 1
    assert hw.ram_total_gb > 0.5
    assert hw.free_disk_gb >= 0.0
    assert isinstance(hw.available_backends, list) and "faster-whisper-cpu" in hw.available_backends
    assert hw.recommended_backend in {"mlx", "faster-whisper", "whisper.cpp"}


def test_gpu_failure_gracefully_falls_back_to_cpu() -> None:
    # Requesting unsupported/failing adapter triggers clean CPU fallback on decode
    eng = WhisperEngine(backend="faster-whisper", model_size="tiny", compute_type="int8")

    class _FailingGPUBackend:
        backend_id = "faster-whisper-cuda"

        def decode(self, *args, **kwargs) -> RawASRDecode:  # noqa: ARG002
            raise RuntimeError("Simulated CUDA driver OOM")

        def detect_languages(self, *args, **kwargs):  # noqa: ARG002
            return None

    eng._adapter = _FailingGPUBackend()  # type: ignore[assignment]
    res = eng.transcribe(
        np.zeros(4000, dtype=np.float32),
        language="en",
        constraint_mode="single",
        expected_languages=["en"],
        primary_language="en",
    )
    assert res.fallback_triggered is True
    assert eng.backend == "faster-whisper"


def test_model_recommender_multilingual_safety_and_low_ram_cpu() -> None:
    low_cpu_hw = HardwareProfile(
        os_name="Windows",
        os_version="11",
        architecture="AMD64",
        cpu_brand="Intel Core i5-1135G7",
        cpu_vendor="Intel",
        cpu_cores_physical=4,
        cpu_cores_logical=8,
        ram_total_gb=8.0,
        ram_available_gb=3.5,
        free_disk_gb=25.0,
        is_apple_silicon=False,
        gpu_vendor="Intel Integrated",
        gpu_name="Iris Xe",
        gpu_vram_gb=0.0,
        mlx_available=False,
        cuda_available=False,
        whisper_cpp_available=False,
        acceleration_verified=False,
        available_backends=["faster-whisper-cpu"],
        installed_models=[],
        recommended_backend="faster-whisper",
        recommended_model="base",
        recommended_compute_type="int8",
        ollama_installed=False,
    )

    # Never keeps .en suffix for multilingual users!
    rec_multi = recommend_model_configuration(
        low_cpu_hw,
        expected_languages=["en", "te"],
        desired_mode="balanced",
        measured_rtf=1.35,
        override_model="small.en",
    )
    assert not rec_multi["recommended_model"].endswith(".en")
    assert rec_multi["recommended_mode"] == "high_accuracy_recording"
    assert rec_multi["delayed_mode_advisory"] is True


def test_system_hardware_and_calibrate_endpoints(client: TestClient) -> None:
    uid = uuid.uuid4().hex[:8]
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": f"v3hw_{uid}@speakify.local",
            "username": f"v3hw_{uid}",
            "password": "StrongPassword123!",
            "full_name": "V3 Hardware Tester",
        },
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    hw_resp = client.get("/api/system/hardware")
    assert hw_resp.status_code == 200
    hw_data = hw_resp.json()
    assert "hardware" in hw_data
    assert "available_backends" in hw_data["hardware"]
    assert "indic_research_catalog" in hw_data

    cal_resp = client.post("/api/system/calibrate", headers=headers)
    assert cal_resp.status_code == 200
    cal = cal_resp.json()
    assert cal["calibration"]["calibration_clip_sec"] == 1.5
    assert cal["calibration"]["measured_rtf"] >= 0.0
    assert "tradeoff_summary" in cal["recommendation"]
    assert FasterWhisperBackend().is_available() is True
