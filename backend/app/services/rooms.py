"""Multi-device Live Room manager for WebSocket caption broadcasting & access control."""

from __future__ import annotations

import secrets
import string
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import WebSocket


def generate_room_code(length: int = 6) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


@dataclass
class RoomParticipant:
    client_id: str
    display_name: str
    role: str  # host | participant | readonly
    preferred_translation: str | None
    websocket: WebSocket
    joined_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class LiveRoom:
    room_code: str
    session_id: str
    host_user_id: str
    title: str
    allow_readonly: bool = True
    expires_at: datetime = field(default_factory=lambda: datetime.now(UTC) + timedelta(hours=6))
    participants: dict[str, RoomParticipant] = field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        return datetime.now(UTC) > self.expires_at

    def summary(self) -> dict:
        return {
            "room_code": self.room_code,
            "session_id": self.session_id,
            "title": self.title,
            "participant_count": len(self.participants),
            "expires_at": self.expires_at.isoformat(),
            "participants": [
                {
                    "client_id": p.client_id,
                    "display_name": p.display_name,
                    "role": p.role,
                    "preferred_translation": p.preferred_translation,
                }
                for p in self.participants.values()
            ],
        }


class RoomManager:
    """In-memory coordinator for multi-device live caption rooms."""

    def __init__(self) -> None:
        self._rooms: dict[str, LiveRoom] = {}

    def create_or_get_room(
        self, *, room_code: str | None, session_id: str, host_user_id: str, title: str
    ) -> LiveRoom:
        code = (room_code or generate_room_code()).upper()
        if code in self._rooms and not self._rooms[code].is_expired:
            return self._rooms[code]
        room = LiveRoom(
            room_code=code,
            session_id=session_id,
            host_user_id=host_user_id,
            title=title,
        )
        self._rooms[code] = room
        return room

    def get_room(self, room_code: str) -> LiveRoom | None:
        room = self._rooms.get(room_code.upper())
        if room and room.is_expired:
            self._rooms.pop(room_code.upper(), None)
            return None
        return room

    def list_rooms_for_user(self, user_id: str) -> list[dict]:
        active: list[dict] = []
        expired: list[str] = []
        for code, room in self._rooms.items():
            if room.is_expired:
                expired.append(code)
            elif room.host_user_id == user_id:
                active.append(room.summary())
        for code in expired:
            self._rooms.pop(code, None)
        return active

    async def join(
        self,
        *,
        room_code: str,
        client_id: str,
        display_name: str,
        role: str,
        preferred_translation: str | None,
        websocket: WebSocket,
    ) -> LiveRoom | None:
        room = self.get_room(room_code)
        if not room:
            return None
        room.participants[client_id] = RoomParticipant(
            client_id=client_id,
            display_name=display_name,
            role=role,
            preferred_translation=preferred_translation,
            websocket=websocket,
        )
        await self.broadcast(room_code, {"type": "room_state", "room": room.summary()})
        return room

    async def leave(self, room_code: str, client_id: str) -> None:
        room = self._rooms.get(room_code.upper())
        if not room:
            return
        room.participants.pop(client_id, None)
        await self.broadcast(room_code, {"type": "room_state", "room": room.summary()})

    async def broadcast(self, room_code: str, payload: dict) -> None:
        room = self.get_room(room_code)
        if not room:
            return
        dead: list[str] = []
        for cid, participant in list(room.participants.items()):
            try:
                await participant.websocket.send_json(payload)
            except Exception:
                dead.append(cid)
        for cid in dead:
            room.participants.pop(cid, None)


_room_manager = RoomManager()


def get_room_manager() -> RoomManager:
    return _room_manager
