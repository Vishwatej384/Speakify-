"""Full API & WebSocket integration tests (Auth, Isolation, CRUD, Exports, Rooms, WS)."""

from __future__ import annotations

import numpy as np
from fastapi.testclient import TestClient


def _signup_and_headers(client: TestClient, username: str, email: str) -> tuple[dict[str, str], str]:
    res = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "username": username,
            "full_name": f"User {username}",
            "password": "StrongPassword123!",
            "preferred_language": "auto",
        },
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


def test_health_and_hardware(client: TestClient) -> None:
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    hw = client.get("/api/system/hardware")
    assert hw.status_code == 200
    assert "cpu_brand" in hw.json()["hardware"]


def test_auth_signup_login_profile_isolation(client: TestClient) -> None:
    headers_a, _ = _signup_and_headers(client, "alice_dev", "alice@speakify.local")
    headers_b, _ = _signup_and_headers(client, "bob_dev", "bob@speakify.local")

    # Login verification
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "alice_dev", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["user"]["username"] == "alice_dev"

    # Bad login fails cleanly
    bad_login = client.post(
        "/api/auth/login",
        json={"identifier": "alice_dev", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    # Alice creates demo session
    demo = client.post("/api/sessions/demo", headers=headers_a)
    assert demo.status_code == 201
    sess_id = demo.json()["session"]["id"]

    # Bob cannot access Alice's session (strict isolation)
    forbidden = client.get(f"/api/sessions/{sess_id}", headers=headers_b)
    assert forbidden.status_code == 404

    # Alice can view, rename, summarize, search, export, and rename speaker
    detail = client.get(f"/api/sessions/{sess_id}", headers=headers_a)
    assert detail.status_code == 200
    segments = detail.json()["segments"]
    assert len(segments) >= 4

    # Edit segment
    seg_id = segments[0]["id"]
    edited = client.patch(
        f"/api/sessions/{sess_id}/segments/{seg_id}",
        headers=headers_a,
        json={"text": "Edited confirmed caption text"},
    )
    assert edited.status_code == 200
    assert edited.json()["segment"]["is_edited"] is True

    # Speaker rename
    spk = client.post(
        f"/api/sessions/{sess_id}/speakers",
        headers=headers_a,
        json={"speaker_key": "Speaker 1", "display_name": "Dr. Rao"},
    )
    assert spk.status_code == 200

    # Exports
    for fmt in ("txt", "csv", "json", "pdf", "srt", "vtt"):
        exp = client.get(f"/api/sessions/{sess_id}/export?fmt={fmt}", headers=headers_a)
        assert exp.status_code == 200
        assert len(exp.content) > 20

    # Action items list & CSV export
    acts = client.get("/api/actions", headers=headers_a)
    assert acts.status_code == 200
    assert len(acts.json()["action_items"]) >= 1
    act_csv = client.get("/api/actions/export?fmt=csv", headers=headers_a)
    assert act_csv.status_code == 200

    # Search & Chat RAG
    srch = client.get("/api/search?q=Friday&mode=hybrid", headers=headers_a)
    assert srch.status_code == 200
    assert srch.json()["total"] >= 1

    chat = client.post(
        "/api/chat",
        headers=headers_a,
        json={"question": "What did Speaker 2 say about Friday?", "session_id": sess_id},
    )
    assert chat.status_code == 200
    assert len(chat.json()["citations"]) >= 1


def test_vocabulary_and_upload_validation(client: TestClient) -> None:
    headers, _ = _signup_and_headers(client, "vocab_user", "vocab@speakify.local")

    v_add = client.post(
        "/api/vocabulary",
        headers=headers,
        json={"term": "Speakify", "category": "project", "language": "en"},
    )
    assert v_add.status_code == 201
    term_id = v_add.json()["term"]["id"]

    v_list = client.get("/api/vocabulary", headers=headers)
    assert any(t["id"] == term_id for t in v_list.json()["terms"])

    v_del = client.delete(f"/api/vocabulary/{term_id}", headers=headers)
    assert v_del.status_code == 200

    # Reject invalid upload extension
    bad_up = client.post(
        "/api/upload",
        headers=headers,
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_up.status_code == 400


def test_websocket_live_stream_and_room(client: TestClient) -> None:
    headers, token = _signup_and_headers(client, "ws_user", "ws@speakify.local")

    created = client.post(
        "/api/sessions",
        headers=headers,
        json={
            "title": "WS Integration Test",
            "inference_mode": "adaptive",
            "language_mode": "auto",
            "noise_suppression": True,
            "recording_consent": False,
            "create_room": True,
        },
    )
    assert created.status_code == 201
    session_id = created.json()["session"]["id"]
    room_code = created.json()["session"]["room_code"]
    assert room_code

    # Join live room via WebSocket
    with client.websocket_connect(f"/ws/rooms/{room_code}?name=Tester&role=readonly") as room_ws:
        hist = room_ws.receive_json()
        assert hist["type"] == "room_state" or hist["type"] == "room_history"

    # Connect live transcribe WebSocket, stream silent PCM16 frames, pause, resume, config, stop
    with client.websocket_connect(f"/ws/transcribe/{session_id}?token={token}") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"

        silence_pcm16 = np.zeros(8000, dtype=np.int16).tobytes()
        ws.send_bytes(silence_pcm16)
        ws.send_json({"type": "config", "noise_suppression": False, "mode": "fast"})
        ws.send_json({"type": "pause"})
        ws.send_json({"type": "resume"})
        ws.send_json({"type": "stop"})

        # Drain control/telemetry messages cleanly
        for _ in range(5):
            try:
                msg = ws.receive_json()
                if msg.get("type") == "status":
                    break
            except Exception:
                break
