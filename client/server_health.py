"""
Periodic server health check.

Runs in a background thread and fires a callback only on state changes —
so the LED isn't being repainted every cycle. Also exposes `check_now()`
so callers can poke a check at boot or after a failed query.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

log = logging.getLogger("maya-client")


class ServerHealthMonitor:
    def __init__(
        self,
        server_client,
        on_change: Callable[[bool], None],
        interval_seconds: int = 600,
    ):
        self._server = server_client
        self._on_change = on_change
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_ok: bool | None = None  # None = never checked

    def check_now(self) -> bool:
        ok = self._server.health_check()
        if ok != self._last_ok:
            log.info(f"Server health: {'reachable' if ok else 'UNREACHABLE'}")
            self._last_ok = ok
            try:
                self._on_change(ok)
            except Exception as e:
                log.error(f"Health callback failed: {e}")
        return ok

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.check_now()
            self._stop.wait(self._interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
