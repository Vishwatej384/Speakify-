"""Pytest configuration with isolated per-run SQLite database."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Point Speakify to a temporary database & storage directory BEFORE importing app
_TMP_DIR = Path(tempfile.mkdtemp(prefix="speakify_test_"))
os.environ["SPEAKIFY_DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DIR / 'test.db'}"
os.environ["SPEAKIFY_RECORDINGS_DIR"] = str(_TMP_DIR / "recordings")
os.environ["SPEAKIFY_UPLOADS_DIR"] = str(_TMP_DIR / "uploads")
os.environ["SPEAKIFY_SECRET_KEY"] = "speakify-test-secret-key-at-least-32-chars"
os.environ["SPEAKIFY_DISABLE_RATE_LIMIT"] = "1"

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> TestClient:
    with TestClient(app) as c:
        yield c
