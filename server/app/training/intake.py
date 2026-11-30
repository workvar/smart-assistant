"""Accept a new training sample from any source and grade it."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import numpy as np

from ..wake.phrase_match import match_score
from .quality import assess
from .samples import Sample

if TYPE_CHECKING:
    from ..services import Services


async def intake(services: "Services", pcm: np.ndarray, kind: str, source: str,
                 label: str = "") -> Sample:
    phrase_score: Optional[float] = None
    transcript = ""
    if kind in ("positive", "negative") and services.asr.ready and len(pcm) > 1600:
        result = await services.asr.atranscribe(pcm, prompt="", language="en")
        transcript = result.text
        phrase_score = match_score(transcript, services.wake_phrases,
                                   services.profile.wake.confusables)  # type: ignore[attr-defined]
    report = assess(pcm, kind, phrase_score, transcript)
    assert services.samples is not None
    sample = services.samples.add(pcm, kind, source, report, label)
    services.bus.publish("training", "sample", {
        "id": sample.id, "kind": kind, "source": source, "accepted": sample.accepted,
        "reasons": sample.reasons, "transcript": transcript,
    })
    return sample
