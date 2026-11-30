"""Voice activity detection: Silero (ONNX) with an energy fallback.

Supports both Silero exports in circulation:
  * v4: inputs (input, sr, h, c)
  * v5: inputs (input, state, sr) and expects 64 samples of left context
Each device pipeline owns its own instance because the model is stateful.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from .pcm import FRAME_SAMPLES, SAMPLE_RATE, int16_to_float, rms

log = logging.getLogger("smart_assistant.audio")


def find_silero_model() -> Path | None:
    candidates: list[Path] = []
    try:
        import openwakeword

        base = Path(openwakeword.__file__).parent / "resources" / "models"
        candidates.append(base / "silero_vad.onnx")
    except Exception:  # noqa: BLE001
        pass
    try:
        import silero_vad  # type: ignore[import-not-found]

        base = Path(silero_vad.__file__).parent / "data"
        candidates += [base / "silero_vad.onnx", base / "silero_vad_16k_op15.onnx"]
    except Exception:  # noqa: BLE001
        pass
    return next((p for p in candidates if p.exists()), None)


class SileroVAD:
    name = "silero"

    def __init__(self, model_path: Path):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self._sess = ort.InferenceSession(str(model_path), sess_options=opts,
                                          providers=["CPUExecutionProvider"])
        names = {i.name for i in self._sess.get_inputs()}
        self._v5 = "state" in names
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._h = np.zeros((2, 1, 64), dtype=np.float32)
        self._c = np.zeros((2, 1, 64), dtype=np.float32)
        self._context = np.zeros(64, dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = int16_to_float(frame[:FRAME_SAMPLES])
        if len(x) < FRAME_SAMPLES:
            x = np.pad(x, (0, FRAME_SAMPLES - len(x)))
        sr = np.array(SAMPLE_RATE, dtype=np.int64)
        if self._v5:
            inp = np.concatenate([self._context, x])[np.newaxis, :]
            out, self._state = self._sess.run(None, {"input": inp, "state": self._state, "sr": sr})
            self._context = x[-64:]
        else:
            out, self._h, self._c = self._sess.run(
                None, {"input": x[np.newaxis, :], "sr": sr, "h": self._h, "c": self._c})
        return float(np.asarray(out).reshape(-1)[0])


class EnergyVAD:
    """Adaptive energy detector used when no Silero model is available."""

    name = "energy"

    def __init__(self, margin_db: float = 9.0):
        self.margin = 10 ** (margin_db / 20)
        self.reset()

    def reset(self) -> None:
        self._floor = 200.0

    def __call__(self, frame: np.ndarray) -> float:
        level = rms(frame)
        if level < self._floor:
            self._floor = 0.9 * self._floor + 0.1 * level
        else:
            self._floor = 0.999 * self._floor + 0.001 * level
        ratio = level / (self._floor * self.margin + 1e-6)
        return float(np.clip(ratio - 0.5, 0.0, 1.0))


def make_vad() -> SileroVAD | EnergyVAD:
    path = find_silero_model()
    if path is not None:
        try:
            return SileroVAD(path)
        except Exception as exc:  # noqa: BLE001
            log.warning("Silero VAD failed to load (%s); using energy VAD", exc)
    else:
        log.warning("Silero VAD model not found; using energy VAD")
    return EnergyVAD()
