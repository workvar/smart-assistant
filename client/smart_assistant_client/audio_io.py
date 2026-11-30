"""PyAudio microphone input and speaker output (callback mode, low latency)."""
from __future__ import annotations

import logging
from typing import Callable

import numpy as np

from .mixer import Mixer
from .protocol import FRAME_SAMPLES, MIC_RATE

log = logging.getLogger("smart_assistant.audio")


class AudioIO:
    def __init__(self, mixer: Mixer, on_mic: Callable[[bytes], None],
                 input_device: int = -1, output_device: int = -1, mic_gain: float = 1.0):
        import pyaudio

        self._pa = pyaudio.PyAudio()
        self._pyaudio = pyaudio
        self.mixer = mixer
        self._on_mic = on_mic
        self._gain = mic_gain
        self.xruns = 0
        self._in = self._open_input(input_device)
        self._out = self._open_output(output_device)

    def _open_input(self, device: int):
        pa = self._pyaudio
        kwargs = dict(format=pa.paInt16, channels=1, rate=MIC_RATE, input=True,
                      frames_per_buffer=FRAME_SAMPLES, stream_callback=self._mic_cb)
        if device >= 0:
            kwargs["input_device_index"] = device
        stream = self._pa.open(**kwargs)
        log.info("microphone open (device %s, %d Hz)", device, MIC_RATE)
        return stream

    def _open_output(self, device: int):
        pa = self._pyaudio
        kwargs = dict(format=pa.paInt16, channels=1, rate=self.mixer.rate, output=True,
                      frames_per_buffer=512, stream_callback=self._out_cb)
        if device >= 0:
            kwargs["output_device_index"] = device
        stream = self._pa.open(**kwargs)
        log.info("speaker open (device %s, %d Hz)", device, self.mixer.rate)
        return stream

    def _mic_cb(self, in_data, frame_count, time_info, status):
        if status:
            self.xruns += 1
        if self._gain != 1.0:
            x = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) * self._gain
            in_data = np.clip(x, -32768, 32767).astype(np.int16).tobytes()
        self._on_mic(in_data)
        return (None, self._pyaudio.paContinue)

    def _out_cb(self, in_data, frame_count, time_info, status):
        if status:
            self.xruns += 1
        return (self.mixer.render(frame_count), self._pyaudio.paContinue)

    def close(self) -> None:
        for stream in (self._in, self._out):
            try:
                stream.stop_stream()
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        self._pa.terminate()


def list_devices() -> str:
    import pyaudio

    pa = pyaudio.PyAudio()
    lines = []
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        kinds = []
        if info.get("maxInputChannels", 0) > 0:
            kinds.append("in")
        if info.get("maxOutputChannels", 0) > 0:
            kinds.append("out")
        lines.append(f"{i:3d}  {'/'.join(kinds):6s}  {info['name']}  ({int(info['defaultSampleRate'])} Hz)")
    pa.terminate()
    return "\n".join(lines)
