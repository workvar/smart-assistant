"""Resolve wake-word model files from the active personalization profile.

`[WAKE_WORD] model` in config.ini is a comma-separated list. The token
`auto` (or an empty value) expands to the active profile's
`wake.model_file`, stored next to the client. Any other token is used as
given, so extra models such as a DJ wake word still work:

    model = auto, ./hello_john.onnx
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List

from persona import get_profile

log = logging.getLogger("maya.wake_model")

AUTO = "auto"


def profile_model_path(base_dir: Path) -> Path:
    """Where the active profile's wake model is expected to live."""
    return (base_dir / get_profile().wake.model_file).resolve()


def resolve_wake_models(configured: str, base_dir: Path) -> List[str]:
    """Turn the config value into a list of model paths for the detector."""
    tokens = [t.strip() for t in (configured or "").split(",") if t.strip()]
    if not tokens:
        tokens = [AUTO]

    models: List[str] = []
    for token in tokens:
        if token.lower() == AUTO:
            path = profile_model_path(base_dir)
            if not path.is_file():
                phrases = ", ".join(get_profile().wake.phrases)
                log.warning(
                    "Profile wake model %s not found. Train it with "
                    "scripts/train_wake_word.sh (phrases: %s).",
                    path.name, phrases,
                )
            models.append(str(path))
        else:
            models.append(token)
    return models
