"""
Host detection + Raspberry-Pi-specific runtime tuning.

`apply_pi_runtime_tuning()` MUST be called before importing numpy / onnxruntime
/ scipy, because BLAS thread-count env vars are read once at import time.
"""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path


_PI_DT_MODEL = Path("/proc/device-tree/model")
_PI_CPUINFO  = Path("/proc/cpuinfo")


def is_raspberry_pi() -> bool:
    """Return True if the current host is a Raspberry Pi."""
    try:
        if _PI_DT_MODEL.exists():
            if "raspberry pi" in _PI_DT_MODEL.read_text(errors="ignore").lower():
                return True
    except OSError:
        pass

    try:
        if _PI_CPUINFO.exists():
            for line in _PI_CPUINFO.read_text(errors="ignore").splitlines():
                key, _, val = line.partition(":")
                if key.strip().lower() == "model" and "raspberry pi" in val.lower():
                    return True
    except OSError:
        pass

    return False


def host_summary() -> str:
    return f"{platform.system()} / {platform.machine()} ({platform.node()})"


def apply_pi_runtime_tuning(verbose: bool = True) -> dict:
    """
    Set environment + return a config dict tuned for the current host.

    On a Pi: cap BLAS/OMP threads so numpy + onnxruntime don't oversubscribe
    the 4 cores (default oversubscription doubles training time on Pi 4/5).
    On laptops/servers: leave defaults alone.

    Returns a dict the caller can use to configure later imports, e.g.:
        cfg["ort_threads"]          # int, threads for ORT SessionOptions
        cfg["inference_framework"]  # "onnx" on Pi, "onnx" elsewhere too
        cfg["is_pi"]                # bool
    """
    is_pi = is_raspberry_pi()

    if is_pi:
        cores = max(1, os.cpu_count() or 4)
        threads = min(cores, 4)            # Pi 4/5 have 4 cores
        # These three cover the BLAS backends shipped by faster-whisper / sklearn
        # / scipy / openwakeword on aarch64 Linux. Must be set BEFORE numpy etc.
        for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                    "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                    "VECLIB_MAXIMUM_THREADS"):
            os.environ.setdefault(var, str(threads))
        cfg = {
            "is_pi":               True,
            "ort_threads":         threads,
            "inference_framework": "onnx",   # tflite-runtime is fragile on Pi 5
        }
        if verbose:
            print(f"[platform] Raspberry Pi detected ({host_summary()}) — "
                  f"capping BLAS/ORT threads at {threads}.")
    else:
        cfg = {
            "is_pi":               False,
            "ort_threads":         0,        # 0 = ORT default (all cores)
            "inference_framework": "onnx",
        }
        if verbose:
            print(f"[platform] Non-Pi host ({host_summary()}) — using defaults.")

    return cfg


def make_ort_session_options(cfg: dict):
    """Build an onnxruntime.SessionOptions tuned for the host. Import lazily
    so callers don't pay the ORT import cost just to get a config dict."""
    import onnxruntime as ort
    so = ort.SessionOptions()
    if cfg.get("is_pi") and cfg.get("ort_threads"):
        so.intra_op_num_threads = cfg["ort_threads"]
        so.inter_op_num_threads = 1
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return so
