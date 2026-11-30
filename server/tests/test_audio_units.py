"""Audio primitives: ring buffer, denoiser, endpointer, barge-in detector."""
from __future__ import annotations

import numpy as np

from app.audio.levels import LevelMeter
from app.audio.ring_buffer import RingBuffer
from app.audio.spectral_denoiser import SpectralDenoiser
from app.device.barge_in import BargeInDetector
from app.device.capture import CaptureEvent, UtteranceCapture
from app.settings import BargeInSettings, ListenSettings

RATE = 16000


def test_ring_buffer_wraps_and_reads_by_absolute_index():
    ring = RingBuffer(1.0)
    data = np.arange(40000, dtype=np.int16)
    for i in range(0, len(data), 512):
        ring.write(data[i:i + 512])
    assert ring.total == 40000
    assert ring.oldest == 40000 - 16000
    assert np.array_equal(ring.read(39000, 39010), data[39000:39010])
    assert ring.read(0, 100).size == 0  # already overwritten
    assert np.array_equal(ring.last(0.01), data[-160:])


def test_spectral_denoiser_cuts_steady_noise_but_keeps_tone():
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 800, RATE * 3).astype(np.float32)
    t = np.arange(RATE) / RATE
    speech = 6000 * np.sin(2 * np.pi * 440 * t) * (np.sin(2 * np.pi * 3 * t) > 0)  # bursty, like syllables
    signal = noise.copy()
    signal[2 * RATE:] += speech
    den = SpectralDenoiser()
    out = np.concatenate([den.process(signal[i:i + 512].astype(np.int16)) for i in range(0, len(signal), 512)])
    noise_in = np.std(signal[RATE:2 * RATE])
    noise_out = np.std(out[RATE:2 * RATE].astype(np.float32))
    assert noise_out < noise_in * 0.5, "steady noise should drop by more than 6 dB"
    assert np.std(out[2 * RATE:].astype(np.float32)) > 1500, "the tone must survive"


def test_spectral_denoiser_is_transparent_at_zero_strength():
    den = SpectralDenoiser(strength=0)
    x = (np.random.default_rng(2).normal(0, 3000, 4096)).astype(np.int16)
    out = np.concatenate([den.process(x[i:i + 512]) for i in range(0, len(x), 512)])
    # 256-sample latency, otherwise identical.
    assert np.allclose(out[512:].astype(int), x[256:-256].astype(int), atol=2)


def feed(capture: UtteranceCapture, pattern: list[tuple[float, float]], start: int = 0):
    """pattern: (vad, seconds) pairs. Returns events with their sample index."""
    events, idx = [], start
    for vad, secs in pattern:
        for _ in range(int(secs * RATE / 512)):
            idx += 512
            ev = capture.feed(vad, idx, 512)
            if ev:
                events.append((ev, idx))
    return events


def test_endpointer_detects_start_pause_and_end():
    cap = UtteranceCapture(0, ListenSettings(end_silence_ms=600))
    events = [e for e, _ in feed(cap, [(0.0, 0.3), (0.9, 1.0), (0.0, 1.0)])]
    assert events == [CaptureEvent.SPEECH_START, CaptureEvent.PAUSE, CaptureEvent.END]
    assert abs(cap.end - int(1.3 * RATE)) < 1024


def test_unfinished_phrase_earns_more_time():
    cap = UtteranceCapture(0, ListenSettings(end_silence_ms=600, extended_silence_ms=1500))
    feed(cap, [(0.9, 1.0)])
    cap.note_partial("I want to know about the")
    assert CaptureEvent.END not in [e for e, _ in feed(cap, [(0.0, 1.0)])]
    assert CaptureEvent.END in [e for e, _ in feed(cap, [(0.0, 0.8)])]


def test_no_speech_timeout_and_max_length():
    cap = UtteranceCapture(0, ListenSettings(no_speech_timeout_s=2.0))
    assert feed(cap, [(0.0, 2.5)])[-1][0] == CaptureEvent.NO_SPEECH
    cap = UtteranceCapture(0, ListenSettings(max_utterance_s=4.0))
    assert feed(cap, [(0.9, 5.0)])[-1][0] == CaptureEvent.TOO_LONG


def test_wake_tail_is_not_counted_as_the_request():
    cap = UtteranceCapture(0, ListenSettings(no_speech_timeout_s=3.0), after_wake=True)
    events = [e for e, _ in feed(cap, [(0.9, 0.3), (0.0, 3.0)])]
    assert CaptureEvent.SPEECH_START not in events
    assert events[-1] == CaptureEvent.NO_SPEECH


def test_barge_in_needs_speech_louder_than_echo():
    cfg = BargeInSettings(min_speech_ms=300, vad_threshold=0.7, echo_margin_db=6)
    det = BargeInDetector(LevelMeter())
    idx = 0
    hits = []
    # Echo of the assistant's voice: voiced but at the echo level.
    for _ in range(60):
        idx += 512
        hits.append(det.feed(0.8, -30.0, idx, 512, cfg))
    assert not any(h is not None for h in hits), "echo alone must not interrupt"
    # A person close to the mic: 12 dB above the echo.
    found = None
    for _ in range(20):
        idx += 512
        found = det.feed(0.95, -18.0, idx, 512, cfg) or found
    assert found is not None
