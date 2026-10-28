"""
Wake-word detection with runtime false-positive guards.

Background: the raw model score is noisy. A single 80 ms frame can spike
above threshold on an unrelated word, and conversely a genuine "Hello Maya"
often produces a run of moderately-confident frames rather than one very
confident frame. Thresholding a single frame therefore forces a bad trade:
raise it and real activations get missed, lower it and passing conversation
sets Maya off.

Two guards break that trade-off so the threshold can be set low enough to
catch real activations without the false fires:

  1. N-of-M voting — fire only when at least `trigger_frames` of the last
     `trigger_window` frames cleared the threshold. A lone spike is ignored;
     a genuine utterance clears it easily because the wake phrase spans
     several frames.
  2. Refractory period — after firing, ignore detections for a moment so one
     utterance can't retrigger while the recorder is spinning up.

Optionally also gates on openWakeWord's built-in Silero VAD, which discards
frames containing no human speech at all (fans, doors, chair scrapes).

Note that these are runtime mitigations. If the underlying model is weak the
real fix is retraining it — see train_wake_word.py.
"""
from __future__ import annotations

import logging
import time
from collections import deque

import numpy as np

log = logging.getLogger("maya-client")


class WakeWordDetector:
    """Multi-model wake-word detector with voting and refractory guards.

    `process()` returns the *name* of the model that fired (truthy) or None
    (falsy) — so `if wake_detect.process(chunk):` still reads naturally,
    while callers that need to route on which wake word fired can capture
    the return value.
    """

    def __init__(
        self,
        models,
        threshold: float,
        inference_framework: str,
        trigger_frames: int = 2,
        trigger_window: int = 6,
        refractory_seconds: float = 1.5,
        vad_threshold: float = 0.0,
        noise_suppression: bool = False,
    ):
        if isinstance(models, str):
            models = [models]
        log.info(
            f"Loading wake word model(s) {models} (framework: {inference_framework})..."
        )
        from openwakeword.model import Model as WakeWordModel

        kwargs = dict(
            wakeword_models=list(models),
            inference_framework=inference_framework,
        )
        # Silero VAD gate. openWakeWord zeroes any frame it judges to
        # contain no speech, which removes a whole class of mechanical
        # false positives at almost no CPU cost.
        if vad_threshold > 0:
            kwargs["vad_threshold"] = vad_threshold
        # Speex noise suppression needs the optional `speexdsp-ns` wheel,
        # which is not always installable on the Pi. Degrade rather than
        # refuse to start.
        if noise_suppression:
            kwargs["enable_speex_noise_suppression"] = True

        try:
            self.model = WakeWordModel(**kwargs)
        except Exception as e:  # noqa: BLE001
            log.warning(
                f"Wake word model rejected optional guards ({e}); "
                "retrying without VAD / noise suppression."
            )
            kwargs.pop("vad_threshold", None)
            kwargs.pop("enable_speex_noise_suppression", None)
            self.model = WakeWordModel(**kwargs)

        self.threshold = threshold
        self.trigger_frames = max(1, trigger_frames)
        self.refractory_seconds = max(0.0, refractory_seconds)
        self._votes: dict[str, deque] = {
            name: deque(maxlen=max(self.trigger_frames, trigger_window))
            for name in self.model.models
        }
        self._muted_until = 0.0

        log.info(
            f"Wake word model(s) ready: {list(self.model.models.keys())} "
            f"(threshold={threshold:.2f}, vote={self.trigger_frames}/"
            f"{trigger_window} frames, refractory={self.refractory_seconds:.1f}s"
            + (f", vad={vad_threshold:.2f}" if vad_threshold > 0 else "")
            + ")"
        )

    # ------------------------------------------------------------------ #
    def _reset_votes(self) -> None:
        for dq in self._votes.values():
            dq.clear()

    def process(self, audio_chunk: np.ndarray, debug: bool = False):
        """Return the model name that fired, or None."""
        predictions = self.model.predict(audio_chunk)

        if time.monotonic() < self._muted_until:
            # Still in the refractory window — keep the model's internal
            # buffers fed, but don't act and don't accumulate votes.
            return None

        for name, confidence in predictions.items():
            votes = self._votes.setdefault(name, deque(maxlen=self.trigger_frames))
            votes.append(confidence >= self.threshold)

            if debug and confidence > 0.05:
                log.info(
                    f"[debug] wake score '{name}': {confidence:.3f} "
                    f"(votes {sum(votes)}/{len(votes)})"
                )

            if sum(votes) >= self.trigger_frames:
                log.info(
                    f"Wake word detected! model='{name}' "
                    f"confidence={confidence:.3f} "
                    f"({sum(votes)}/{len(votes)} frames over {self.threshold:.2f})"
                )
                self.model.reset()
                self._reset_votes()
                self._muted_until = time.monotonic() + self.refractory_seconds
                return name

        return None
