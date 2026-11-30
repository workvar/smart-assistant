"""Registry of connected devices."""
from __future__ import annotations

from typing import Optional

from .session import DeviceSession


class DeviceHub:
    def __init__(self) -> None:
        self._sessions: dict[str, DeviceSession] = {}
        self.known: dict[str, float] = {}  # device id -> last disconnect time

    def add(self, session: DeviceSession) -> Optional[DeviceSession]:
        """Register a session; returns any previous session with the same id."""
        previous = self._sessions.get(session.id)
        self._sessions[session.id] = session
        return previous

    def remove(self, session: DeviceSession, when: float) -> None:
        if self._sessions.get(session.id) is session:
            del self._sessions[session.id]
            self.known[session.id] = when

    def get(self, device_id: str) -> Optional[DeviceSession]:
        return self._sessions.get(device_id)

    def first(self) -> Optional[DeviceSession]:
        return next(iter(self._sessions.values()), None)

    def resolve(self, device_id: Optional[str]) -> DeviceSession:
        session = self.get(device_id) if device_id else self.first()
        if session is None:
            raise LookupError("no device is connected" if not device_id else f"device {device_id} is not connected")
        return session

    def all(self) -> list[DeviceSession]:
        return list(self._sessions.values())

    def refresh_detectors(self) -> None:
        for session in self._sessions.values():
            session.refresh_detector()
