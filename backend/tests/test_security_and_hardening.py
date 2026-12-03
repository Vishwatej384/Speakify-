"""Security, production JWT config, rate limiting, retention purge, and authorization tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.database.engine import get_session_factory
from app.database.models import SpeechSession, User
from app.main import _purge_expired_sessions
from app.services.security import (
    DEFAULT_DEV_SECRET,
    SlidingWindowRateLimiter,
    resolve_effective_secret_key,
)


def test_production_rejects_default_jwt_secret(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="SPEAKIFY_SECRET_KEY"):
        resolve_effective_secret_key(DEFAULT_DEV_SECRET, "production", tmp_path)

    dev_secret = resolve_effective_secret_key(DEFAULT_DEV_SECRET, "development", tmp_path)
    assert dev_secret != DEFAULT_DEV_SECRET
    assert len(dev_secret) >= 32
    # Subsequent calls reuse the same persisted local secret
    assert resolve_effective_secret_key(DEFAULT_DEV_SECRET, "development", tmp_path) == dev_secret


def test_rate_limiter_enforces_429() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
    limiter.check("k1")
    limiter.check("k1")
    limiter.check("k1")
    with pytest.raises(HTTPException) as exc:
        limiter.check("k1")
    assert exc.value.status_code == 429
    assert "Retry-After" in (exc.value.headers or {})


def test_room_host_spoofing_downgraded_and_archive_export(client: TestClient) -> None:
    r1 = client.post(
        "/api/auth/signup",
        json={
            "email": "host@speakify.local",
            "username": "host_user",
            "full_name": "Host User",
            "password": "HostPassword123!",
        },
    )
    assert r1.status_code == 201
    host_tok = r1.json()["access_token"]
    host_headers = {"Authorization": f"Bearer {host_tok}"}

    sess = client.post(
        "/api/sessions",
        headers=host_headers,
        json={"title": "Auth Room Session", "create_room": True},
    )
    assert sess.status_code == 201
    room_code = sess.json()["session"]["room_code"]

    # Unauthenticated visitor trying ?role=host must be downgraded to readonly
    with client.websocket_connect(f"/ws/rooms/{room_code}?name=Attacker&role=host") as ws:
        msg = ws.receive_json()
        room_info = msg.get("room") or {}
        roles = [p["role"] for p in room_info.get("participants", [])]
        assert "host" not in roles
        assert "readonly" in roles

    # Authenticated host passing ?token= retains host role
    with client.websocket_connect(
        f"/ws/rooms/{room_code}?name=RealHost&role=host&token={host_tok}"
    ) as ws:
        msg = ws.receive_json()
        room_info = msg.get("room") or {}
        roles = [p["role"] for p in room_info.get("participants", [])]
        assert "host" in roles

    # Export-all archive works for export-before-deletion
    client.post("/api/sessions/demo", headers=host_headers)
    arch = client.get("/api/privacy/export-all", headers=host_headers)
    assert arch.status_code == 200
    data = arch.json()
    assert len(data["sessions"]) >= 2


@pytest.mark.asyncio
async def test_retention_purge_removes_only_expired_sessions() -> None:
    factory = get_session_factory()
    async with factory() as db:
        u = User(
            email="ret@speakify.local",
            username="ret_user",
            full_name="Retention User",
            password_hash="x",
        )
        db.add(u)
        await db.flush()
        old_s = SpeechSession(
            user_id=u.id,
            title="Expired",
            expires_at=datetime.now(UTC) - timedelta(days=2),
        )
        fresh_s = SpeechSession(
            user_id=u.id,
            title="Active",
            expires_at=datetime.now(UTC) + timedelta(days=10),
        )
        db.add_all([old_s, fresh_s])
        await db.commit()
        old_id, fresh_id = old_s.id, fresh_s.id

    await _purge_expired_sessions()

    async with factory() as db:
        assert await db.get(SpeechSession, old_id) is None
        assert await db.get(SpeechSession, fresh_id) is not None
