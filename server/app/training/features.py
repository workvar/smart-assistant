"""openWakeWord embedding features, the input to the wake classifier."""
from __future__ import annotations

import numpy as np

CHUNK = 1280       # 80 ms
N_FRAMES = 16      # 16 x 80 ms = 1.28 s window
EMBED_DIM = 96
FEATURE_DIM = N_FRAMES * EMBED_DIM


def make_preprocessor():
    from openwakeword.utils import AudioFeatures

    return AudioFeatures(inference_framework="onnx")


def windows(pcm: np.ndarray, preprocessor) -> np.ndarray:
    """One (N_FRAMES, EMBED_DIM) snapshot per 80 ms chunk of the clip."""
    audio = pcm.astype(np.int16)
    n_chunks = len(audio) // CHUNK
    if n_chunks < N_FRAMES:
        pad = np.zeros(CHUNK * (N_FRAMES - n_chunks + 1), dtype=np.int16)
        audio = np.concatenate([pad, audio])
        n_chunks = len(audio) // CHUNK
    preprocessor.reset()
    snaps = []
    for k in range(n_chunks):
        preprocessor(audio[k * CHUNK:(k + 1) * CHUNK])
        snaps.append(preprocessor.get_features(N_FRAMES)[0])
    return np.asarray(snaps, dtype=np.float32)


def positive_rows(snaps: np.ndarray, take_last: int = 3) -> list[np.ndarray]:
    """The phrase has just ended in the last few windows of a trimmed clip."""
    return [s.reshape(-1) for s in snaps[-take_last:]]


def negative_rows(snaps: np.ndarray, stride: int = 2) -> list[np.ndarray]:
    return [s.reshape(-1) for s in snaps[::stride]]
