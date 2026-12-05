"""Phase D V3 tests: cross-platform deployment modes, split requirement bundles, and launcher scripts."""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings

ROOT_DIR = Path(__file__).resolve().parents[2]


def test_deployment_modes_local_hosted_demo_and_readiness(client: TestClient) -> None:
    uid = uuid.uuid4().hex[:8]
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": f"v3mode_{uid}@speakify.local",
            "username": f"v3mode_{uid}",
            "password": "StrongPassword123!",
            "full_name": "Deployment Mode Tester",
        },
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    settings = get_settings()
    orig_mode = settings.deployment_mode
    try:
        for mode in ("local", "hosted", "demo"):
            settings.deployment_mode = mode
            ready = client.get("/api/ready")
            assert ready.status_code == 200
            assert ready.json()["deployment_mode"] == mode

            health = client.get("/api/health")
            assert health.status_code == 200
            assert health.json()["deployment_mode"] == mode

        # In Public Demo Mode, persistent server-side audio recording saving is forbidden
        settings.deployment_mode = "demo"
        denied = client.post(
            "/api/sessions",
            headers=headers,
            json={
                "title": "Demo recording test",
                "recording_consent": True,
                "inference_mode": "balanced",
            },
        )
        assert denied.status_code == 403
        assert "Public Demo Mode" in denied.json()["detail"]

        # Without persistent recording consent, demo session creation succeeds cleanly
        allowed = client.post(
            "/api/sessions",
            headers=headers,
            json={
                "title": "Demo ephemeral test",
                "recording_consent": False,
                "inference_mode": "balanced",
            },
        )
        assert allowed.status_code == 201
    finally:
        settings.deployment_mode = orig_mode


def test_split_requirement_bundles_free_open_source_and_valid() -> None:
    backend_dir = ROOT_DIR / "backend"
    bundles = [
        "requirements-base.txt",
        "requirements-cpu.txt",
        "requirements-apple.txt",
        "requirements-cuda.txt",
        "requirements-optional-ai.txt",
    ]
    forbidden_paid_sdks = ("openai==", "deepgram", "assemblyai", "elevenlabs")
    for name in bundles:
        path = backend_dir / name
        assert path.exists(), f"Missing split dependency bundle: {name}"
        text = path.read_text(encoding="utf-8")
        assert len(text.strip()) > 0
        lowered = text.lower()
        for bad in forbidden_paid_sdks:
            assert bad not in lowered, f"Forbidden paid SDK {bad} in {name}"


def test_cross_platform_setup_and_runner_scripts_valid() -> None:
    scripts_dir = ROOT_DIR / "scripts"
    expected_scripts = [
        "setup_macos.sh",
        "setup_linux.sh",
        "setup_windows.ps1",
        "run_dev.sh",
        "run_dev.ps1",
        "run_production.sh",
        "run_production.ps1",
    ]
    for name in expected_scripts:
        path = scripts_dir / name
        assert path.exists(), f"Missing script: {name}"
        content = path.read_text(encoding="utf-8")
        assert len(content.strip()) > 50
        if name.endswith(".sh"):
            res = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
            assert res.returncode == 0, f"Syntax error in {name}: {res.stderr}"
