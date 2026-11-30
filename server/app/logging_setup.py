"""Console (and optional file) logging."""
from __future__ import annotations

import logging


def setup_logging(level: str = "INFO", log_file: str = "") -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(level=getattr(logging, level, logging.INFO), handlers=handlers,
                        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s", datefmt="%H:%M:%S")
    for noisy in ("kokoro_onnx", "kokoro", "misaki", "phonemizer", "httpx", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
