"""Import a folder of WAV files as wake word training samples.

    python -m app.tools.import_samples <folder of WAV files> --kind positive

Each file goes through the same quality check as a recording made in the
admin UI, so bad takes are flagged rather than silently trained on. The
speech-recognition check is skipped here (no models are loaded), so review
positives in the UI if in doubt.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ..audio.pcm import decode_audio_file
from ..config import load_config
from ..training.quality import assess
from ..training.samples import KINDS, SampleStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--kind", choices=KINDS, required=True)
    parser.add_argument("--config", default=None)
    args = parser.parse_args()

    store = SampleStore(load_config(args.config).data_dir / "wake_samples")
    files = sorted(p for p in args.folder.rglob("*") if p.suffix.lower() in (".wav", ".mp3", ".m4a", ".flac"))
    taken = 0
    for path in files:
        try:
            pcm = decode_audio_file(path.read_bytes())
        except ValueError as exc:
            print(f"skip {path.name}: {exc}")
            continue
        report = assess(pcm, args.kind)
        store.add(pcm, args.kind, "upload", report, label=path.name)
        taken += int(report.accepted)
        if not report.accepted:
            print(f"not used {path.name}: {'; '.join(report.reasons)}")
    print(f"imported {len(files)} file(s) as {args.kind}; {taken} passed the quality check")


if __name__ == "__main__":
    main()
