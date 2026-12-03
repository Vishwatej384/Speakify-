"""Phase B tests: single-use WS tickets, /api/ready, Public Demo Mode, and Alembic migrations."""

from __future__ import annotations

import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import get_settings


def _create_user_headers(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    uid = uuid.uuid4().hex[:8]
    resp = client.post(
        "/api/auth/signup",
        json={
            "email": f"{tag}_{uid}@speakify.local",
            "username": f"{tag}_{uid}",
            "password": "StrongPassword123!",
            "full_name": f"{tag.title()} User",
        },
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


def test_ws_ticket_single_use_and_scope_enforcement(client: TestClient) -> None:
    headers, _ = _create_user_headers(client, "wsticket")
    sess_resp = client.post(
        "/api/sessions",
        headers=headers,
        json={"title": "Ticket WS Session", "language_mode": "en", "inference_mode": "balanced"},
    )
    assert sess_resp.status_code == 201
    session_id = sess_resp.json()["session"]["id"]

    # Issue a single-use ticket scoped to this session
    t_resp = client.post(f"/api/auth/ws-ticket?scope=transcribe&resource_id={session_id}", headers=headers)
    assert t_resp.status_code == 200
    ticket_data = t_resp.json()
    assert ticket_data["expires_in_sec"] == 60
    ticket = ticket_data["ticket"]

    # First WebSocket connection with the ticket succeeds
    with client.websocket_connect(f"/ws/transcribe/{session_id}?ticket={ticket}") as ws:
        ws.send_json({"type": "pause"})
        ws.send_json({"type": "stop"})

    # Replaying the exact same single-use ticket must fail (code 1008)
    failed_replay = False
    try:
        with client.websocket_connect(f"/ws/transcribe/{session_id}?ticket={ticket}"):
            pass
    except WebSocketDisconnect as exc:
        failed_replay = exc.code == 1008
    assert failed_replay is True

    # Ticket issued for another session must fail on this session_id
    other_t = client.post(
        "/api/auth/ws-ticket?scope=transcribe&resource_id=other-session-id",
        headers=headers,
    ).json()["ticket"]
    failed_scope = False
    try:
        with client.websocket_connect(f"/ws/transcribe/{session_id}?ticket={other_t}"):
            pass
    except WebSocketDisconnect as exc:
        failed_scope = exc.code == 1008
    assert failed_scope is True


def test_readiness_endpoint_reports_db_and_asr(client: TestClient) -> None:
    resp = client.get("/api/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["database"] == "ok"
    assert data["database_dialect"] in {"sqlite", "postgresql"}
    assert "asr" in data and "backend" in data["asr"]
    assert data["deployment_mode"] in {"local", "demo"}


def test_public_demo_mode_blocks_uploads_and_recording_storage(client: TestClient) -> None:
    headers, _ = _create_user_headers(client, "demomode")
    settings = get_settings()
    orig_mode = settings.deployment_mode
    try:
        settings.deployment_mode = "demo"
        # Creating a session with consented audio storage must fail in demo mode
        sess_resp = client.post(
            "/api/sessions",
            headers=headers,
            json={"title": "Demo Blocked Storage", "recording_consent": True},
        )
        assert sess_resp.status_code == 403

        # Upload endpoint must also return 403 in demo mode
        upload_resp = client.post(
            "/api/upload",
            headers=headers,
            files={"file": ("clip.wav", b"RIFF0000WAVEfmt ", "audio/wav")},
        )
        assert upload_resp.status_code == 403
    finally:
        settings.deployment_mode = orig_mode


def test_alembic_upgrade_head_on_fresh_sqlite(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")
    assert db_file.exists()
    # Running upgrade head a second time is idempotent
    command.upgrade(alembic_cfg, "head")
