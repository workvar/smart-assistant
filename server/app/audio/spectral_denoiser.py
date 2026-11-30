"""Streaming Wiener-filter noise reduction with a tracked noise floor.

No dependencies beyond numpy. Works on 50 percent overlapped STFT frames with a
square-root Hann window, which reconstructs perfectly when the gain is 1, so
speech is not coloured when the room is quiet.

The noise estimate rises slowly and falls fast. Steady sounds (fans, air
conditioning, traffic hum) are learned within a second or two, while speech,
which is never steady for long, barely moves the estimate. The gain uses the
decision-directed a-priori SNR, which avoids the "musical noise" warble of
plain spectral subtraction.
"""
from __future__ import annotations

import numpy as np

N_FFT = 512
HOP = N_FFT // 2
_WINDOW = np.sqrt(np.hanning(N_FFT + 1)[:-1]).astype(np.float32)


class SpectralDenoiser:
    name = "spectral"

    def __init__(self, strength: float = 1.0, floor_db: float = -18.0):
        self.strength = strength
        self.floor = float(10 ** (floor_db / 20))
        self._in = np.zeros(N_FFT, dtype=np.float32)
        self._out = np.zeros(N_FFT, dtype=np.float32)
        self._noise: np.ndarray | None = None
        self._prev_clean_power = np.zeros(N_FFT // 2 + 1, dtype=np.float32)
        self._frames_seen = 0
        self._pending = np.zeros(0, dtype=np.float32)

    def reset(self) -> None:
        self.__init__(self.strength)

    def process(self, pcm: np.ndarray) -> np.ndarray:
        """Denoise one block. Output length equals input length (16 ms delay)."""
        x = np.concatenate([self._pending, pcm.astype(np.float32)])
        out_parts = []
        while len(x) >= HOP:
            out_parts.append(self._hop(x[:HOP]))
            x = x[HOP:]
        self._pending = x
        out = np.concatenate(out_parts) if out_parts else np.zeros(0, np.float32)
        if len(out) < len(pcm):  # only possible for odd block sizes
            out = np.concatenate([np.zeros(len(pcm) - len(out), np.float32), out])
        return np.clip(out[: len(pcm)], -32768, 32767).astype(np.int16)

    def _hop(self, samples: np.ndarray) -> np.ndarray:
        self._in = np.concatenate([self._in[HOP:], samples])
        spec = np.fft.rfft(self._in * _WINDOW)
        power = (spec.real ** 2 + spec.imag ** 2).astype(np.float32) + 1e-6
        noise = self._track_noise(power)

        post_snr = np.maximum(power / (noise * self.strength + 1e-6) - 1.0, 0.0)
        prio_snr = 0.96 * self._prev_clean_power / (noise + 1e-6) + 0.04 * post_snr
        gain = np.maximum(prio_snr / (1.0 + prio_snr), self.floor)
        if self.strength <= 0:
            gain = np.ones_like(gain)
        self._prev_clean_power = (gain ** 2) * power

        frame = np.fft.irfft(spec * gain, n=N_FFT).astype(np.float32) * _WINDOW
        self._out += frame
        ready = self._out[:HOP].copy()
        self._out = np.concatenate([self._out[HOP:], np.zeros(HOP, np.float32)])
        return ready

    def _track_noise(self, power: np.ndarray) -> np.ndarray:
        self._frames_seen += 1
        if self._noise is None:
            self._noise = power.copy()
            return self._noise
        if self._frames_seen < 20:
            # Bootstrap: plain average over the first ~160 ms.
            self._noise += (power - self._noise) / self._frames_seen
            return self._noise
        falling = power < self._noise
        self._noise = np.where(
            falling,
            0.80 * self._noise + 0.20 * power,
            0.995 * self._noise + 0.005 * power,
        ).astype(np.float32)
        return self._noise
