"""
Output device auto-detection.

Prefers the Raspberry Pi's 3.5mm headphone jack ("bcm2835 Headphones")
so audio doesn't accidentally end up on HDMI when the user hasn't
manually configured an output device. Both the ALSA path (`aplay -D ...`
for TTS) and the PyAudio path (output_device_index for the wake chirp
and thinking tone) are covered, since they use different identifiers
for the same physical device.

If no headphone-style device is found, returns None and callers fall
back to the system default.
"""

from __future__ import annotations

import logging
import re
import subprocess
from typing import Optional

log = logging.getLogger("maya-client")

# Patterns ranked most-specific → least-specific. The first pattern that
# yields a match wins, so a Pi's `bcm2835 Headphones` always beats a
# generic "Analog" device on the same machine.
_HEADPHONE_PATTERNS = [
    re.compile(r"bcm2835\s*Headphones", re.IGNORECASE),
    re.compile(r"\bHeadphones?\b", re.IGNORECASE),
    re.compile(r"\b3\.?5\s*mm\b", re.IGNORECASE),
    re.compile(r"\bHeadphone\s*Jack\b", re.IGNORECASE),
    re.compile(r"\bAnalog\b", re.IGNORECASE),
]

# Anything we never want to auto-pick.
_EXCLUDE = re.compile(r"HDMI|vc4hdmi|DisplayPort", re.IGNORECASE)


def find_alsa_headphones() -> Optional[str]:
    """Return an `aplay -D` device string for the 3.5mm jack, or None.

    Parses the output of `aplay -l` and selects the first card+device
    pair whose description matches a headphone pattern (skipping HDMI).
    """
    try:
        result = subprocess.run(
            ["aplay", "-l"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    out = result.stdout or ""

    for pattern in _HEADPHONE_PATTERNS:
        for line in out.splitlines():
            if not line.startswith("card "):
                continue
            if _EXCLUDE.search(line):
                continue
            if not pattern.search(line):
                continue
            m = re.match(r"card\s+(\d+):.*?device\s+(\d+):", line)
            if m:
                return f"plughw:{m.group(1)},{m.group(2)}"
    return None


def find_pyaudio_headphones(pa) -> Optional[int]:
    """Return a PyAudio output-device index for the 3.5mm jack, or None."""
    for pattern in _HEADPHONE_PATTERNS:
        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if info.get("maxOutputChannels", 0) <= 0:
                continue
            name = str(info.get("name", ""))
            if _EXCLUDE.search(name):
                continue
            if pattern.search(name):
                return i
    return None
