"""End-to-end wake word training run (blocking; called from a worker thread)."""
from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import augment as aug
from . import classifier, features, synth
from .negatives import GENERIC_NEGATIVES, near_miss_phrases, noise_clips

log = logging.getLogger("smart_assistant.training")
Progress = Callable[[str, float, str], None]  # stage, fraction 0..1, message


@dataclass
class TrainingInput:
    name: str
    phrases: list[str]
    real_positive: list[np.ndarray]
    real_negative: list[np.ndarray]
    background: list[np.ndarray]
    confusables: dict = field(default_factory=dict)
    synth_positive: int = 120
    synth_negative: int = 240
    augment_positive: int = 5
    augment_negative: int = 2
    seed: int = 7


@dataclass
class TrainingOutput:
    onnx_path: Path
    evaluation: classifier.Evaluation
    counts: dict
    warnings: list[str]


def _split(items: list, fraction: float, rng) -> tuple[list, list]:
    if len(items) < 5:
        return items, []
    idx = rng.permutation(len(items))
    cut = max(1, int(len(items) * fraction))
    return [items[i] for i in idx[cut:]], [items[i] for i in idx[:cut]]


def _slice_long(clips: list[np.ndarray], seconds: float = 2.5) -> list[np.ndarray]:
    win = int(seconds * 16000)
    out = []
    for pcm in clips:
        if len(pcm) <= win * 1.5:
            out.append(pcm)
        else:
            out += [pcm[s:s + win] for s in range(0, len(pcm) - win // 2, win)]
    return out


def run(inp: TrainingInput, tts, progress: Progress, workdir: Optional[Path] = None) -> TrainingOutput:
    rng = np.random.default_rng(inp.seed)
    warnings: list[str] = []
    if len(inp.real_positive) < 20:
        warnings.append(f"only {len(inp.real_positive)} real recordings of the phrase; 30 to 50 from "
                        "several people works much better")

    progress("synth_positive", 0.0, "Generating voices saying the wake phrase")
    variants = [v for p in inp.phrases for v in (p, p.lower() + ".", p + "!", p.replace(" ", ", ", 1))]
    near = near_miss_phrases(inp.phrases, inp.confusables) or GENERIC_NEGATIVES
    neg_texts = [t for pair in zip(near * 4, GENERIC_NEGATIVES * 4) for t in pair]
    try:
        syn_pos = synth.render_many(tts, variants, inp.synth_positive,
                                    lambda i: progress("synth_positive", i / inp.synth_positive * 0.25, ""))
        progress("synth_negative", 0.25, "Generating near misses and other speech")
        syn_neg = synth.render_many(tts, neg_texts, inp.synth_negative,
                                    lambda i: progress("synth_negative", 0.25 + i / inp.synth_negative * 0.2, ""))
    except RuntimeError as exc:
        syn_pos, syn_neg = [], []
        warnings.append(f"no synthetic voices ({exc}); training on recordings only")
    if len(syn_pos) + len(inp.real_positive) < 10:
        raise RuntimeError("not enough positive audio: record samples or install the Kokoro voices")

    train_real_pos, test_real_pos = _split(inp.real_positive, 0.2, rng)
    train_real_neg, test_real_neg = _split(_slice_long(inp.real_negative), 0.2, rng)
    train_syn_pos, test_syn_pos = _split(syn_pos, 0.15, rng)
    train_syn_neg, test_syn_neg = _split(syn_neg, 0.15, rng)
    backgrounds = inp.background or None

    progress("augment", 0.45, "Adding room echo, noise and speed changes")
    pos_train = []
    for pcm in train_syn_pos + train_real_pos * 3:  # real recordings weigh more
        pos_train += aug.augment_many(pcm, rng, inp.augment_positive, backgrounds)
    neg_train = []
    for pcm in train_syn_neg + train_real_neg * 2 + _slice_long(inp.background):
        neg_train += aug.augment_many(pcm, rng, inp.augment_negative, backgrounds)
    neg_train += noise_clips(rng, max(10, len(neg_train) // 8))

    progress("features", 0.55, "Extracting audio features")
    pre = features.make_preprocessor()
    total = len(pos_train) + len(neg_train)
    X, y = [], []
    for i, pcm in enumerate(pos_train + neg_train):
        snaps = features.windows(aug.time_shift(pcm, rng, 0.3) if i < len(pos_train) else pcm, pre)
        rows = features.positive_rows(snaps, 4) if i < len(pos_train) else features.negative_rows(snaps)
        X += rows
        y += [1 if i < len(pos_train) else 0] * len(rows)
        if i % 25 == 0:
            progress("features", 0.55 + 0.3 * i / max(1, total), f"{i}/{total} clips")
    X_arr, y_arr = np.asarray(X, np.float32), np.asarray(y)
    n_pos = int(y_arr.sum())
    if len(y_arr) - n_pos > n_pos * 8:
        keep_neg = rng.choice(np.where(y_arr == 0)[0], n_pos * 8, replace=False)
        keep = np.concatenate([np.where(y_arr == 1)[0], keep_neg])
        X_arr, y_arr = X_arr[keep], y_arr[keep]

    progress("train", 0.86, f"Training on {len(y_arr)} windows")
    pipe, cv_f1 = classifier.fit(X_arr, y_arr)

    progress("evaluate", 0.93, "Testing on held-out recordings")
    test_pos = test_real_pos or test_syn_pos
    test_neg = test_real_neg + test_syn_neg
    pos_rows = [np.stack(features.positive_rows(features.windows(p, pre), 4)) for p in test_pos]
    neg_rows = [np.stack(features.negative_rows(features.windows(n, pre), 1)) for n in test_neg]
    evaluation = classifier.evaluate(pipe, pos_rows, neg_rows, cv_f1)
    if not test_real_pos:
        warnings.append("evaluation used synthetic voices only; record real samples for a true score")

    out_dir = workdir or Path(tempfile.mkdtemp(prefix="wake-"))
    onnx_path = out_dir / "model.onnx"
    classifier.export_onnx(pipe, onnx_path, name=inp.name)
    counts = {"synthetic_positive": len(syn_pos), "synthetic_negative": len(syn_neg),
              "real_positive": len(inp.real_positive), "real_negative": len(inp.real_negative),
              "background": len(inp.background), "windows": int(len(y_arr))}
    progress("done", 1.0, "Model ready")
    return TrainingOutput(onnx_path, evaluation, counts, warnings)
