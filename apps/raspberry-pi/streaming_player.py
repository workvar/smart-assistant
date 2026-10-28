"""
Queue-fed PyAudio output — plays raw PCM chunks as they arrive.

The streaming WebSocket pipeline pushes int16 mono PCM chunks into
`feed()`; a background thread keeps PyAudio's output stream busy
with whatever's in the queue. This is what makes the user hear Maya
start speaking before the LLM has finished generating her reply.
"""
from __future__ import annotations

import logging
import queue
import threading
from typing import Optional

import pyaudio

log = logging.getLogger("maya-client")


class StreamingPlayer:
    """Reusable PCM player.

    The PyAudio output stream is opened on the first `start()` call and
    kept open for the lifetime of the player. Subsequent `start()` calls
    just reset the queue + spawn a new write thread, eliminating the
    100-200 ms ALSA `pa.open()` cost from the hot path of every reply.
    Use `shutdown()` at app shutdown to release the device.
    """

    # Sentinel pushed into the queue to signal end-of-stream.
    _EOS = object()

    def __init__(
        self,
        pa: pyaudio.PyAudio,
        sample_rate: int = 22050,
        channels: int = 1,
        output_device_index: int = -1,
    ):
        self._pa = pa
        self._rate = sample_rate
        self._channels = channels
        self._device = output_device_index
        self._q: "queue.Queue[object]" = queue.Queue(maxsize=128)
        self._thread: Optional[threading.Thread] = None
        self._stream = None
        self._stopped = threading.Event()

    def _ensure_stream(self) -> None:
        if self._stream is not None:
            return
        kwargs = dict(
            format=pyaudio.paInt16,
            channels=self._channels,
            rate=self._rate,
            output=True,
        )
        if self._device >= 0:
            kwargs["output_device_index"] = self._device
        self._stream = self._pa.open(**kwargs)
        log.info(f"[player] output stream opened @ {self._rate} Hz (persistent)")

    def start(self) -> None:
        """Reset state for a new turn and start the playback thread."""
        self._ensure_stream()
        # Drain any leftover items from a previous turn (defensive).
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        self._stopped.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        log.info("[player] turn started")

    def feed(self, pcm: bytes) -> None:
        """Hand a PCM chunk to the playback thread. Drops silently if stopped."""
        if self._stopped.is_set():
            return
        try:
            self._q.put(pcm, timeout=2.0)
        except queue.Full:
            log.warning("[player] output queue full — dropping chunk")

    def end(self) -> None:
        """Signal end-of-stream; wait for the queue to drain."""
        self._q.put(self._EOS)

    def stop(self) -> None:
        """Hard stop — discards any pending audio."""
        self._stopped.set()
        # Push sentinel to unblock the thread if it's waiting.
        try:
            self._q.put_nowait(self._EOS)
        except queue.Full:
            pass

    def join(self, timeout: float = 10.0) -> None:
        if self._thread:
            self._thread.join(timeout=timeout)
            self._thread = None

    def shutdown(self) -> None:
        """Close the persistent stream. Call once at app shutdown."""
        self.stop()
        self.join(timeout=2.0)
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    # ---------------------------------------------------------------- #
    # internal
    # ---------------------------------------------------------------- #
    def _run(self) -> None:
        # The persistent stream is shared across turns — write into it
        # without ever closing it. Errors here are non-fatal: we just
        # exit the loop and the next start() will spin up a new thread.
        try:
            while True:
                item = self._q.get()
                if item is self._EOS:
                    break
                if self._stopped.is_set():
                    continue
                try:
                    self._stream.write(item)  # type: ignore[union-attr]
                except Exception as e:  # noqa: BLE001
                    log.error(f"[player] write failed: {e}")
                    break
        finally:
            log.info("[player] turn ended")
