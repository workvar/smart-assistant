"""Mixer: the part of the Pi that decides what comes out of the speaker."""
from __future__ import annotations

import numpy as np

from smart_assistant_client.mixer import Mixer


def make():
    events = []
    mixer = Mixer(lambda sid, ev: events.append((sid, ev)))
    mixer.set_volume(1.0)
    return mixer, events


def loud(n: int) -> bytes:
    return (np.ones(n, dtype=np.int16) * 10000).tobytes()


def test_plays_stream_and_reports_started_then_drained():
    mixer, events = make()
    mixer.start(1)
    mixer.feed(1, loud(1024))
    mixer.end(1)
    first = np.frombuffer(mixer.render(512), np.int16)
    assert first.max() > 0
    assert events == [(1, "started")]
    mixer.render(512)
    mixer.render(512)  # buffer now empty and the stream was ended
    assert (1, "drained") in events
    assert mixer.stream_id is None


def test_not_drained_until_server_says_end():
    mixer, events = make()
    mixer.start(2)
    mixer.feed(2, loud(512))
    for _ in range(4):
        mixer.render(512)  # network underrun: buffer empty but no play_end yet
    assert (2, "drained") not in events


def test_stale_audio_from_old_stream_is_dropped():
    mixer, _ = make()
    mixer.start(3)
    mixer.feed(99, loud(512))
    assert not np.frombuffer(mixer.render(512), np.int16).any()


def test_stop_fades_out_and_reports_stopped():
    mixer, events = make()
    mixer.start(4)
    mixer.feed(4, loud(22050))
    mixer.render(256)
    mixer.stop(4, fade_ms=10)
    out = np.frombuffer(mixer.render(512), np.int16)
    assert out[-1] == 0 and out[0] > 0
    assert (4, "stopped") in events
    mixer.feed(4, loud(512))  # late packets after the stop are ignored
    assert not np.frombuffer(mixer.render(512), np.int16).any()


def test_duck_lowers_volume_smoothly():
    mixer, _ = make()
    mixer.start(5)
    mixer.feed(5, loud(22050))
    base = np.abs(np.frombuffer(mixer.render(512), np.int16)).max()
    mixer.duck(0.2)
    for _ in range(10):
        ducked = np.abs(np.frombuffer(mixer.render(512), np.int16)).max()
    assert ducked < base * 0.3
    mixer.unduck()
    for _ in range(10):
        back = np.abs(np.frombuffer(mixer.render(512), np.int16)).max()
    assert back > base * 0.9


def test_cue_plays_without_a_stream():
    mixer, events = make()
    mixer.cue(loud(256))
    assert np.frombuffer(mixer.render(512), np.int16).any()
    assert events == []
