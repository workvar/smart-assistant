"""TOML reader that works on Python 3.9 through 3.13."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

try:
    import tomllib as _toml  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as _toml  # type: ignore[no-redef]


def read_toml(path: Path) -> Dict[str, Any]:
    with open(path, "rb") as fh:
        return _toml.load(fh)
