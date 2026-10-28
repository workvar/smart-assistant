"""Locate profile directories and resolve a profile name to a file."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator, Optional, Union

from .errors import ProfileError

ENV_PROFILE = "PERSONA_PROFILE"
ENV_PROFILES_DIR = "PERSONA_PROFILES_DIR"
DEFAULT_PROFILE = "maya-devi-university"
PROFILE_FILE = "profile.toml"
DEFAULTS_FILE = Path(__file__).with_name("defaults.toml")


def _candidate_roots() -> Iterator[Path]:
    yield from Path(__file__).resolve().parents
    yield from Path.cwd().resolve().parents
    yield Path.cwd().resolve()


def find_profiles_dir() -> Path:
    """Return the directory that holds one sub-folder per profile."""
    override = os.environ.get(ENV_PROFILES_DIR)
    if override:
        return Path(override).expanduser().resolve()
    for root in _candidate_roots():
        candidate = root / "profiles"
        if candidate.is_dir():
            return candidate
    raise ProfileError(
        "No 'profiles' directory found. Set "
        f"{ENV_PROFILES_DIR} or run from inside the repository."
    )


def resolve_profile_path(source: Optional[Union[str, Path]] = None) -> Path:
    """Turn a name, directory, or .toml path into a profile.toml path.

    Order: explicit argument, then $PERSONA_PROFILE, then the default.
    """
    value = source or os.environ.get(ENV_PROFILE) or DEFAULT_PROFILE
    path = Path(str(value)).expanduser()
    if path.is_file():
        return path.resolve()
    if path.is_dir() and (path / PROFILE_FILE).is_file():
        return (path / PROFILE_FILE).resolve()
    named = find_profiles_dir() / str(value) / PROFILE_FILE
    if named.is_file():
        return named
    raise ProfileError(f"Profile '{value}' not found (looked for {named}).")
