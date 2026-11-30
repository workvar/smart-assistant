"""A real (small) wake word training run through openWakeWord features."""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("openwakeword")
pytest.importorskip("sklearn")

from app.training import trainer  # noqa: E402

from .fakes import FakeTts  # noqa: E402

RATE = 16000


def phrase(rng, f0: float) -> np.ndarray:
    """Two 'syllables' with a pitch glide: a stand-in for "Hel-lo Ma-ya"."""
    parts = []
    for start, end, dur in ((f0, f0 * 1.4, 0.25), (f0 * 1.2, f0 * 0.8, 0.35)):
        t = np.arange(int(dur * RATE)) / RATE
        freq = np.linspace(start, end, t.size)
        parts.append(np.sin(2 * np.pi * np.cumsum(freq) / RATE) * np.hanning(t.size))
        parts.append(np.zeros(int(0.05 * RATE)))
    pcm = np.concatenate([np.zeros(4000), *parts, np.zeros(4000)]) * rng.uniform(6000, 12000)
    return pcm.astype(np.int16)


def other(rng) -> np.ndarray:
    t = np.arange(int(1.2 * RATE)) / RATE
    pcm = np.sin(2 * np.pi * rng.uniform(500, 900) * t) * (np.sin(2 * np.pi * 4 * t) > 0) * 7000
    return (pcm + rng.normal(0, 300, t.size)).astype(np.int16)


def test_training_produces_a_working_model(tmp_path):
    rng = np.random.default_rng(3)
    inp = trainer.TrainingInput(
        name="hello_test", phrases=["Hello Test"],
        real_positive=[phrase(rng, rng.uniform(180, 260)) for _ in range(24)],
        real_negative=[other(rng) for _ in range(24)],
        background=[rng.normal(0, 200, RATE * 3).astype(np.int16)],
        augment_positive=2, augment_negative=1,
    )
    stages = []
    out = trainer.run(inp, FakeTts(), lambda st, fr, msg: stages.append(st), workdir=tmp_path)
    assert stages[-1] == "done"
    assert out.onnx_path.exists()
    assert any("no synthetic voices" in w for w in out.warnings)
    assert out.evaluation.positives > 0 and out.evaluation.negatives > 0

    from openwakeword.model import Model

    model = Model(wakeword_models=[str(out.onnx_path)], inference_framework="onnx")

    def max_score(pcm: np.ndarray) -> float:
        model.reset()
        pcm = np.concatenate([pcm, np.zeros(RATE // 2, np.int16)])
        scores = [list(model.predict(pcm[i:i + 1280]).values())[0] for i in range(0, len(pcm) - 1280, 1280)]
        return max(scores)

    pos = np.mean([max_score(phrase(rng, rng.uniform(180, 260))) for _ in range(4)])
    neg = np.mean([max_score(other(rng)) for _ in range(4)])
    assert pos > neg + 0.3, (pos, neg)
