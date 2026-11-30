"""Train the wake classifier, export it to ONNX, and measure it.

The ONNX graph takes openWakeWord embeddings (1, 16, 96) and returns a
probability (1, 1), so openWakeWord loads it like any custom model.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .features import EMBED_DIM, FEATURE_DIM, N_FRAMES


@dataclass
class Evaluation:
    recall: float              # held-out positives detected
    false_accepts: int         # held-out negative clips that fired
    negatives: int
    positives: int
    threshold: float           # suggested threshold
    cv_f1: float


def fit(X: np.ndarray, y: np.ndarray):
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_score
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    best, best_score = None, -1.0
    folds = int(max(2, min(4, y.sum(), (1 - y).sum())))
    for c in (0.05, 0.2, 1.0):
        pipe = Pipeline([("scaler", StandardScaler()),
                         ("clf", LogisticRegression(C=c, max_iter=3000, class_weight="balanced"))])
        score = float(np.mean(cross_val_score(pipe, X, y, cv=folds, scoring="f1")))
        if score > best_score:
            best, best_score = pipe, score
    assert best is not None
    best.fit(X, y)
    return best, best_score


def clip_scores(pipe, clips_rows: list[np.ndarray]) -> np.ndarray:
    """Max probability over all windows of each clip."""
    return np.array([float(pipe.predict_proba(rows)[:, 1].max()) if len(rows) else 0.0
                     for rows in clips_rows])


def evaluate(pipe, pos_rows: list[np.ndarray], neg_rows: list[np.ndarray], cv_f1: float) -> Evaluation:
    pos = clip_scores(pipe, pos_rows)
    neg = clip_scores(pipe, neg_rows)
    # Lowest threshold with no false accepts on held-out negatives, kept in a sane band.
    threshold = float(np.clip((neg.max() + 0.02) if neg.size else 0.5, 0.3, 0.9))
    recall = float(np.mean(pos >= threshold)) if pos.size else 0.0
    false_accepts = int(np.sum(neg >= threshold)) if neg.size else 0
    return Evaluation(round(recall, 3), false_accepts, int(neg.size), int(pos.size),
                      round(threshold, 2), round(cv_f1, 3))


def export_onnx(pipe, path: Path, name: str = "wake_word") -> None:
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    scaler, clf = pipe.named_steps["scaler"], pipe.named_steps["clf"]
    init = numpy_helper.from_array
    inits = [
        init(np.array([-1, FEATURE_DIM], dtype=np.int64), "shape_flat"),
        init(np.array([-1, 1], dtype=np.int64), "shape_out"),
        init(scaler.mean_.astype(np.float32), "mean"),
        init(scaler.scale_.astype(np.float32), "scale"),
        init(clf.coef_.astype(np.float32).T, "coef"),
        init(clf.intercept_.astype(np.float32), "intercept"),
    ]
    nodes = [
        helper.make_node("Reshape", ["x", "shape_flat"], ["flat"]),
        helper.make_node("Sub", ["flat", "mean"], ["centered"]),
        helper.make_node("Div", ["centered", "scale"], ["normed"]),
        helper.make_node("MatMul", ["normed", "coef"], ["logit0"]),
        helper.make_node("Add", ["logit0", "intercept"], ["logit"]),
        helper.make_node("Sigmoid", ["logit"], ["prob"]),
        helper.make_node("Reshape", ["prob", "shape_out"], ["output"]),
    ]
    graph = helper.make_graph(
        nodes, name,
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1, N_FRAMES, EMBED_DIM])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 1])],
        initializer=inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    path.write_bytes(model.SerializeToString())
