#!/usr/bin/env python3
"""
Pre-render every fixed phrase to disk so client.py doesn't have to
synthesise them on every startup.

Run once after install, and again any time you edit phrases.py:

    python prerender_voices.py
    python prerender_voices.py --force   # re-render even if cached
    python prerender_voices.py --clean   # also remove orphan WAVs
    python prerender_voices.py --list    # print what's cached, do nothing

Cache lives in `voice_cache/` next to client.py and is reused across
reboots, so first render pays the Piper cost once and every later boot
is near-instant.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

import phrases
from phrase_cache import CACHE_DIR, PhraseCache, phrase_filename

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("prerender")


def _cache_summary() -> tuple[int, int]:
    files = list(CACHE_DIR.glob("*.wav"))
    total_bytes = sum(f.stat().st_size for f in files)
    return (len(files), total_bytes)


def _list_cache() -> None:
    print(f"Cache directory: {CACHE_DIR}")
    files = sorted(CACHE_DIR.glob("*.wav"))
    if not files:
        print("(empty)")
        return
    # Build a reverse-lookup from filename → phrase using the live phrases.py
    rev = {phrase_filename(p): p for p in phrases.all_phrases() if p}
    for f in files:
        kb = f.stat().st_size / 1024
        label = rev.get(f.name, "(orphan — phrase no longer in phrases.py)")
        print(f"  {f.name}  {kb:6.1f} KB  →  {label!r}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Maya AI — voice phrase pre-renderer",
    )
    ap.add_argument("--force", action="store_true",
                    help="Re-render every phrase, even if a cache file exists")
    ap.add_argument("--clean", action="store_true",
                    help="After rendering, remove WAVs that no longer match any phrase")
    ap.add_argument("--list", action="store_true",
                    help="List the cached files and exit (no rendering)")
    args = ap.parse_args()

    if args.list:
        _list_cache()
        return 0

    cache = PhraseCache()

    if args.force:
        wiped = 0
        for f in CACHE_DIR.glob("*.wav"):
            try:
                f.unlink()
                wiped += 1
            except OSError:
                pass
        log.info(f"--force: deleted {wiped} cached file(s)")

    all_phrases = phrases.all_phrases()
    log.info(f"Pre-rendering {len(all_phrases)} phrase(s) to {CACHE_DIR}...")
    t0 = time.monotonic()
    reused, rendered = cache.prerender(all_phrases)
    elapsed = time.monotonic() - t0
    log.info(f"Done in {elapsed:.1f}s — {reused} reused, {rendered} newly rendered.")

    if args.clean:
        removed = cache.prune_orphans(all_phrases)
        log.info(f"--clean: removed {removed} orphan WAV(s)")

    n_files, n_bytes = _cache_summary()
    log.info(f"Cache: {n_files} file(s), {n_bytes / 1024:.1f} KB on disk")

    # Non-zero exit if any phrase failed to render — useful for CI.
    if reused + rendered < len([p for p in all_phrases if p]):
        log.warning("Some phrases failed to render; see warnings above.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
