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

    def start(self) -> None:
        """Open the output stream and start the playback thread."""
        kwargs = dict(
            format=pyaudio.paInt16,
            channels=self._channels,
            rate=self._rate,
            output=True,
        )
        if self._device >= 0:
            kwargs["output_device_index"] = self._device
        self._stream = self._pa.open(**kwargs)
        self._stopped.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        log.info(f"[player] streaming output started @ {self._rate} Hz")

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

    # ---------------------------------------------------------------- #
    # internal
    # ---------------------------------------------------------------- #
    def _run(self) -> None:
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
            try:
                self._stream.stop_stream()  # type: ignore[union-attr]
                self._stream.close()  # type: ignore[union-attr]
            except Exception:
                pass
            log.info("[player] streaming output stopped")
