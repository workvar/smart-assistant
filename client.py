#!/usr/bin/env python3
"""
Maya AI Receptionist - Universal Client
=========================================
Runs on Raspberry Pi (Linux/ARM), macOS, and Windows.

Usage:
    python client.py [--config path/to/config.ini]
    python client.py --list-devices        # find your microphone index
    python client.py --test-tts            # verify TTS is working

Platform notes:
  Linux/Pi : portaudio via apt, espeak for pyttsx3 backend
  macOS    : portaudio via brew, uses NSSpeechSynthesizer automatically
  Windows  : portaudio via pipwin or binary wheel, uses SAPI5 automatically
"""

import argparse
import configparser
import logging
import os
import platform
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pyaudio

import phrases
import quick_replies
import tts as tts_engine  # local module: Piper if available, pyttsx3 fallback
import audio_output
import easter_eggs
from audio_cue import WakeCue
from audio_recorder import AudioRecorder
from audio_stream import MicrophoneStream
from interrupt import speak_with_interrupt
from led_controller import LEDController
from media_player import MediaPlayer
from music_player import MusicPlayer
from phrase_cache import PhraseCache
from remote_pipeline import RemotePipeline, RemotePipelineUnavailable
from server_client import MayaServerClient
from server_health import ServerHealthMonitor
from streaming_pipeline import StreamingPipeline, StreamingUnavailable
from thinking_sound import ThinkingSound

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------
PLATFORM = platform.system()   # "Linux", "Darwin", "Windows"
IS_LINUX   = PLATFORM == "Linux"
IS_MAC     = PLATFORM == "Darwin"
IS_WINDOWS = PLATFORM == "Windows"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("maya-client")


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------
def load_config(path: str) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    if not Path(path).exists():
        log.error(f"Config file not found: {path}")
        sys.exit(1)
    cfg.read(path)
    return cfg


# ---------------------------------------------------------------------------
# Text-to-Speech — delegates to tts.py
#   - Piper (neural, natural) when its binary + voice model are available
#   - pyttsx3 (espeak/SAPI5/NSSpeech) as a fallback
# rate/volume only apply to the pyttsx3 fallback; Piper ignores them.
# ---------------------------------------------------------------------------
class Speaker:
    def __init__(self, rate: int, volume: float):
        self._rate = rate
        self._volume = volume
        self._cache = PhraseCache()
        # Best-effort: configure pyttsx3 properties up front so the fallback
        # respects the user's rate/volume.
        try:
            import pyttsx3
            eng = pyttsx3.init()
            eng.setProperty("rate", rate)
            eng.setProperty("volume", volume)
            # tts.py caches its own engine; warm it via a no-op call below.
        except Exception as e:
            log.warning(f"pyttsx3 init skipped ({e}); will rely on Piper.")
        log.info(f"TTS engine initialised: {tts_engine.engine_name()} ({PLATFORM})")

    def prerender(self, phrase_list):
        """Make sure every fixed phrase is in the on-disk WAV cache.

        First maps phrases → existing files (cheap, no synthesis). For
        anything still missing (e.g. STARTUP after the text was edited),
        renders it on-demand using whichever synthesizer is available
        (Piper preferred, espeak fallback) — this avoids live TTS on
        the hot path, which on Pis with a broken ALSA default config
        crashes with `aplay: audio open error: Unknown error 524`.
        """
        loaded = self._cache.load_existing(phrase_list)
        total = sum(1 for p in phrase_list if p)
        if loaded >= total:
            log.info(f"Phrase cache: {loaded}/{total} phrases ready.")
            return

        log.info(
            f"Phrase cache: {loaded}/{total} loaded — rendering "
            f"{total - loaded} missing phrase(s) now."
        )
        _, rendered = self._cache.prerender(phrase_list)
        if rendered:
            log.info(f"Phrase cache: rendered {rendered} new phrase(s).")
        # Anything still missing (synthesis failed) will fall through to
        # live TTS at use time. Not fatal, just slower.

    def say(self, text: str):
        log.info(f"Maya says: {text}")
        try:
            if self._cache.has(text):
                self._cache.play(text)
            else:
                tts_engine.speak(text)
        except Exception as e:
            log.error(f"TTS failed: {e}")

    def cleanup(self):
        self._cache.cleanup()


# ---------------------------------------------------------------------------
# Transcriber (Faster-Whisper — CPU, int8, works on all platforms)
# ---------------------------------------------------------------------------
class Transcriber:
    """Local-fallback Whisper. The model is loaded lazily on first
    `transcribe()` call so a remote-pipeline-only happy path never
    pays the 2-5 s + 50-150 MB cost of `faster_whisper.WhisperModel`
    at boot. The first local fallback after server outage takes the
    hit instead, which is the right tradeoff."""

    def __init__(self, model_size: str, language: str = ""):
        self._model_size = model_size
        self.model = None  # populated on first use
        self.language = (language or "").strip().lower() or None
        if self.language:
            log.info(
                f"Whisper transcriber configured ('{model_size}', "
                f"language='{self.language}') — model load deferred to first use."
            )
        else:
            log.info(
                f"Whisper transcriber configured ('{model_size}') — "
                "model load deferred to first use."
            )

    def _ensure_loaded(self) -> None:
        if self.model is not None:
            return
        log.info(f"Loading Whisper model '{self._model_size}' (first use)...")
        from faster_whisper import WhisperModel
        self.model = WhisperModel(self._model_size, device="cpu", compute_type="int8")
        log.info("Whisper model ready.")

    def transcribe(self, wav_path: str):
        """Transcribe audio. Returns text string, or None if language is unsupported."""
        self._ensure_loaded()
        kwargs = dict(
            # beam_size=1 (greedy) is dramatically faster on Pi-class CPUs
            # than beam_size=5 with negligible accuracy loss for short
            # receptionist queries.
            beam_size=1,
            # Client-side trim already removes trailing silence, so
            # Whisper's internal Silero VAD becomes redundant work.
            # Skipping it shaves several seconds of STT time on the Pi.
            vad_filter=False,
            # Whisper otherwise carries hidden context across chunks and
            # on short Pi clips this hallucinates words.
            condition_on_previous_text=False,
        )
        if self.language:
            kwargs["language"] = self.language

        segments, info = self.model.transcribe(wav_path, **kwargs)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        log.info(f"Transcription ({info.language}): '{text}'")
        # When language is pinned we trust the user; otherwise enforce en/hi.
        if not self.language and info.language not in ("hi", "en"):
            log.info(f"Unsupported language '{info.language}' — rejecting transcription")
            return None
        return text


# ---------------------------------------------------------------------------
# Wake word detector
# ---------------------------------------------------------------------------
class WakeWordDetector:
    """Multi-model wake-word detector.

    `process()` returns the *name* of the model that fired (truthy) or
    None (falsy) — so `if wake_detect.process(chunk):` still reads
    naturally, while callers that need to route on which wake word
    fired can capture the return value.
    """

    def __init__(self, models, threshold: float, inference_framework: str):
        if isinstance(models, str):
            models = [models]
        log.info(
            f"Loading wake word model(s) {models} (framework: {inference_framework})..."
        )
        from openwakeword.model import Model as WakeWordModel
        self.model = WakeWordModel(
            wakeword_models=list(models),
            inference_framework=inference_framework,
        )
        self.threshold = threshold
        log.info(f"Wake word model(s) ready: {list(self.model.models.keys())}")

    def process(self, audio_chunk: np.ndarray, debug: bool = False):
        """Return the model name that fired, or None."""
        predictions = self.model.predict(audio_chunk)
        for name, confidence in predictions.items():
            if debug and confidence > 0.05:
                log.info(f"[debug] wake score '{name}': {confidence:.3f}")
            if confidence >= self.threshold:
                log.info(
                    f"Wake word detected! model='{name}' confidence={confidence:.3f}"
                )
                self.model.reset()
                return name
        return None


# ---------------------------------------------------------------------------
# Audio device helpers
# ---------------------------------------------------------------------------
def list_audio_devices():
    """Print available input AND output devices to help choose indices."""
    pa = pyaudio.PyAudio()

    try:
        default_in = pa.get_default_input_device_info().get("index")
    except Exception:
        default_in = None
    try:
        default_out = pa.get_default_output_device_info().get("index")
    except Exception:
        default_out = None

    print("\nAvailable audio INPUT devices:")
    print("-" * 60)
    found_in = False
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info.get("maxInputChannels", 0) > 0:
            mark = " <-- default" if i == default_in else ""
            print(f"  [{i}] {info['name']} (channels: {info['maxInputChannels']}){mark}")
            found_in = True
    if not found_in:
        print("  No input devices found.")

    print("\nAvailable audio OUTPUT devices:")
    print("-" * 60)
    found_out = False
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info.get("maxOutputChannels", 0) > 0:
            mark = " <-- default" if i == default_out else ""
            print(f"  [{i}] {info['name']} (channels: {info['maxOutputChannels']}){mark}")
            found_out = True
    if not found_out:
        print("  No output devices found.")

    print("-" * 60)
    print("Configure in config.ini under [AUDIO]:")
    print("  device_index        = N    # microphone (PyAudio index, -1 = default)")
    print("  output_device_index = N    # cue/thinking tone (PyAudio index, -1 = default)")
    print("  aplay_device        = NAME # TTS via aplay (ALSA name, blank = default)")
    print("\nALSA names for `aplay_device` come from:  aplay -l")
    print("Examples:  plughw:1,0   |   hw:CARD=Headphones   |   default:CARD=UAC2\n")
    pa.terminate()


def open_audio_stream(pa: pyaudio.PyAudio, sample_rate: int, channels: int,
                      chunk_size: int, device_index: int) -> MicrophoneStream:
    """Open a microphone stream, auto-resampling if the device can't do `sample_rate`."""
    if device_index >= 0:
        log.info(f"Using audio device index {device_index}")
    else:
        log.info("Using system default audio input device")

    try:
        return MicrophoneStream(
            pa=pa,
            target_rate=sample_rate,
            channels=channels,
            chunk_size=chunk_size,
            device_index=device_index,
        )
    except OSError as e:
        log.error(
            f"Could not open audio device (index={device_index}): {e}\n"
            "Run: python client.py --list-devices  to see available devices.\n"
            "Then set device_index in config.ini [AUDIO] section."
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Platform-specific inference framework selection
# ---------------------------------------------------------------------------
def resolve_inference_framework(cfg_value: str) -> str:
    """
    auto  → tflite on Linux/ARM (Pi), onnx on macOS/Windows/x86 Linux
    tflite / onnx → use exactly as specified
    """
    if cfg_value.lower() == "auto":
        import platform as _p
        machine = _p.machine().lower()
        if IS_LINUX and ("arm" in machine or "aarch" in machine):
            log.info("ARM Linux detected — using tflite inference framework")
            return "tflite"
        else:
            log.info(f"{PLATFORM}/{machine} detected — using onnx inference framework")
            return "onnx"
    return cfg_value.lower()


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Maya AI Receptionist Client")
    parser.add_argument("--config", default="config.ini", help="Path to config file")
    parser.add_argument("--list-devices", action="store_true",
                        help="List available audio input devices and exit")
    parser.add_argument("--test-tts", action="store_true",
                        help="Speak a test message and exit")
    args = parser.parse_args()

    if args.list_devices:
        list_audio_devices()
        return

    cfg = load_config(args.config)

    # Config values
    server_host       = cfg["SERVER"]["host"]
    server_port       = int(cfg["SERVER"]["port"])
    sample_rate       = int(cfg["AUDIO"]["sample_rate"])
    channels          = int(cfg["AUDIO"]["channels"])
    chunk_size        = int(cfg["AUDIO"]["chunk_size"])
    device_index      = int(cfg["AUDIO"].get("device_index", "-1"))
    output_dev_index  = int(cfg["AUDIO"].get("output_device_index", "-1"))
    aplay_device      = cfg["AUDIO"].get("aplay_device", "").strip()
    # Wake-word models. Accepts a single path or a comma-separated list
    # so the DJ flow can have its own dedicated wake word that bypasses
    # the normal Maya pipeline.
    wake_word_models = [
        m.strip() for m in cfg["WAKE_WORD"]["model"].split(",") if m.strip()
    ]
    wake_word_thresh  = float(cfg["WAKE_WORD"]["threshold"])
    infer_fw_raw      = cfg["WAKE_WORD"].get("inference_framework", "auto")
    # Filename stem of the wake-word model that should jump straight to
    # DJ mode when it fires (e.g. "hello_john"). Empty = no DJ wake word.
    dj_wake_word = cfg["WAKE_WORD"].get("dj_model", "").strip()
    whisper_size      = cfg["WHISPER"]["model_size"]
    whisper_language  = cfg["WHISPER"].get("language", "").strip()
    tts_rate          = int(cfg["TTS"]["rate"])
    tts_volume        = float(cfg["TTS"]["volume"])
    silence_threshold = float(cfg["BEHAVIOR"]["silence_threshold"])
    silence_duration  = float(cfg["BEHAVIOR"]["silence_duration"])
    max_record_secs   = float(cfg["BEHAVIOR"]["max_record_seconds"])
    vad_aggressiveness = int(cfg["BEHAVIOR"].get("vad_aggressiveness", "2"))
    # Hard cap on dead-air after the user has finished speaking. Stops
    # the recorder from running to `max_record_seconds` in noisy rooms.
    max_silence_after_speech = float(
        cfg["BEHAVIOR"].get("max_silence_after_speech", "2.5")
    )
    # Seconds of audio kept buffered during wake-word listening and
    # prepended to the recording so the start of a query spoken right
    # after the wake word isn't lost. 0 disables. See config.ini.
    wake_preroll_seconds = float(
        cfg["BEHAVIOR"].get("wake_preroll_seconds", "0.3")
    )

    # Optional [LED] section — falls back to safe defaults if absent.
    led_section       = cfg["LED"] if cfg.has_section("LED") else {}
    led_enabled       = led_section.get("enabled", "true").lower() == "true"
    led_brightness    = float(led_section.get("brightness", "0.3"))

    # num_pixels accepts a number, OR one of the aliases  n / auto / long / max
    # for a long strip whose exact LED count isn't known. The aliases pick a
    # safe upper-bound (300) — sending data for more pixels than physically
    # exist is harmless, so erring high is the right default for long strips.
    LONG_STRIP_DEFAULT = 300
    np_raw = led_section.get("num_pixels", "8").strip().lower()
    if np_raw in ("n", "auto", "long", "max"):
        led_num_pixels = LONG_STRIP_DEFAULT
        log.info(f"LED num_pixels='{np_raw}' — using {LONG_STRIP_DEFAULT} for long strip")
    else:
        led_num_pixels = int(np_raw)

    # Optional [HEALTH] section.
    health_section    = cfg["HEALTH"] if cfg.has_section("HEALTH") else {}
    health_interval   = int(health_section.get("check_interval", "600"))  # 10 min

    # Optional [REMOTE] section — controls server-side STT/TTS offload.
    remote_section    = cfg["REMOTE"] if cfg.has_section("REMOTE") else {}
    remote_enabled    = remote_section.get("enabled", "true").lower() == "true"
    # Streaming uses a WebSocket so audio plays as it's generated. Defaults
    # ON when remote is enabled — falls back to /ask_audio batch automatically.
    streaming_enabled = remote_section.get("streaming", "true").lower() == "true"

    inference_framework = resolve_inference_framework(infer_fw_raw)

    # Pre-init PyAudio so we can auto-detect the 3.5mm jack for both the
    # ALSA (aplay) and PyAudio output paths. Reused for the input stream
    # and the wake-cue/thinking-tone output later.
    pa = pyaudio.PyAudio()

    # Auto-detect: prefer the Pi's 3.5mm headphone jack over HDMI when the
    # user hasn't explicitly configured an output device. Explicit config
    # always wins — we only fill in blanks here.
    if IS_LINUX:
        if not aplay_device:
            detected = audio_output.find_alsa_headphones()
            if detected:
                aplay_device = detected
                log.info(f"Auto-selected 3.5mm jack for TTS (aplay): {aplay_device}")
        if output_dev_index < 0:
            detected_idx = audio_output.find_pyaudio_headphones(pa)
            if detected_idx is not None:
                output_dev_index = detected_idx
                info = pa.get_device_info_by_index(detected_idx)
                log.info(
                    f"Auto-selected 3.5mm jack for PyAudio: "
                    f"index {detected_idx} ({info.get('name')})"
                )

    # Route every aplay invocation (TTS + cached phrases) to the resolved
    # ALSA device. Empty string = system default. Find names via `aplay -l`.
    tts_engine.set_aplay_device(aplay_device)
    if aplay_device:
        log.info(f"TTS aplay device: {aplay_device}")
    if output_dev_index >= 0:
        log.info(f"PyAudio output device index: {output_dev_index}")

    if args.test_tts:
        speaker = Speaker(rate=tts_rate, volume=tts_volume)
        speaker.say(phrases.TTS_TEST)
        pa.terminate()
        return

    log.info(f"Starting Maya client on {PLATFORM}")

    # Initialise components
    speaker     = Speaker(rate=tts_rate, volume=tts_volume)
    # Tell the TTS module where the Maya server is so phrase pre-rendering
    # can use the server's natural Kokoro voice instead of the local
    # robotic espeak fallback (when Piper isn't installed on the Pi).
    tts_engine.set_server_url(f"http://{server_host}:{server_port}")
    # Pre-render every fixed phrase to a WAV so each utterance during the
    # main loop is just an `aplay` call (no Piper subprocess spinup).
    speaker.prerender(phrases.all_phrases())
    thinking    = ThinkingSound(pa, output_device_index=output_dev_index)
    recorder    = AudioRecorder(
        sample_rate=sample_rate, channels=channels, chunk_size=chunk_size,
        silence_threshold=silence_threshold, silence_duration=silence_duration,
        max_record_seconds=max_record_secs,
        vad_aggressiveness=vad_aggressiveness,
        max_silence_after_speech=max_silence_after_speech,
    )
    transcriber = Transcriber(model_size=whisper_size, language=whisper_language)
    server      = MayaServerClient(host=server_host, port=server_port)
    remote = RemotePipeline(server.base_url) if remote_enabled else None
    streamer: StreamingPipeline | None = None
    if remote_enabled and streaming_enabled:
        try:
            streamer = StreamingPipeline(
                server.base_url, pa, output_device_index=output_dev_index
            )
            log.info("Streaming pipeline enabled — live audio over WebSocket.")
        except StreamingUnavailable as e:
            log.warning(f"Streaming unavailable ({e}); using batch /ask_audio instead.")
            streamer = None
    if remote_enabled:
        log.info("Remote pipeline enabled — STT/TTS will run server-side when reachable.")
    else:
        log.info("Remote pipeline disabled — STT/TTS run locally on the Pi.")
    wake_detect = WakeWordDetector(
        models=wake_word_models,
        threshold=wake_word_thresh,
        inference_framework=inference_framework,
    )
    if dj_wake_word:
        log.info(f"DJ wake word configured: model name '{dj_wake_word}'")

    # LEDs + media player + periodic server health check.
    # When `enabled = false`, build the controller but skip hardware init
    # by passing 0 pixels — every method becomes a no-op.
    led = LEDController(
        num_pixels=led_num_pixels if led_enabled else 0,
        brightness=led_brightness,
    )
    # If the user asked for LEDs in config but the hardware lib didn't
    # load (e.g. neopixel_spi missing, SPI not enabled, not on a Pi),
    # surface that loudly — silent no-op is the wrong default here.
    if led_enabled and led._pixels is None:
        log.warning(
            "[LED] enabled = true but no LED hardware is available. "
            "Run setup_leds.sh, then ./RGBtest.sh to verify, OR set "
            "[LED] enabled = false to silence this warning."
        )
    media = MediaPlayer()
    # On-demand YouTube Music playback ("Hufflepuff <song>"). Routes
    # to the same ALSA device TTS uses so audio comes out the right
    # speaker. No-op if mpv or yt-dlp aren't installed.
    music = MusicPlayer(alsa_device=aplay_device)
    if not music.is_available():
        log.info("[music] disabled — install mpv (apt) and yt-dlp (pip) to enable.")
    health = ServerHealthMonitor(
        server,
        on_change=led.set_server_reachable,
        interval_seconds=health_interval,
    )
    # Server-health probe runs in a daemon thread that does its first
    # check immediately on start(). Calling check_now() here too would
    # block boot for up to 5 s when the server is unreachable — exactly
    # the slow path we want the rest of the client to keep moving past.
    log.info(f"Checking Maya server at {server_host}:{server_port} in background...")
    health.start()

    # Open audio stream (pa was pre-initialised earlier for auto-detection).
    stream = open_audio_stream(pa, sample_rate, channels, chunk_size, device_index)
    wake_cue = WakeCue(pa, output_device_index=output_dev_index)

    log.info("=" * 50)
    log.info("Maya is ready. Listening for wake word...")
    log.info("=" * 50)
    speaker.say(phrases.STARTUP)

    debug_audio = os.environ.get("MAYA_DEBUG_AUDIO") == "1"
    chunk_count = 0
    # Set to True when the user interrupts mid-response with the wake
    # word — skips one round of wake-word listening so we go straight
    # back into recording the next query.
    trigger_now = False
    # One-shot flag so the "Listening for wake word..." status logs once
    # per idle period (each loop iteration would spam it every chunk).
    _wake_log_printed = False

    # Rolling buffer of the most recent raw mic chunks during wake-word
    # listening. On a wake hit we prepend these to the recording so a
    # query run straight into the wake word ("Hey Maya what time is it")
    # isn't clipped. maxlen sized from wake_preroll_seconds.
    from collections import deque as _deque
    preroll_len = max(0, int(round(wake_preroll_seconds * sample_rate / chunk_size)))
    preroll_buffer: _deque = _deque(maxlen=preroll_len) if preroll_len else None
    if preroll_len:
        log.info(
            f"Wake pre-roll enabled: {preroll_len} chunk(s) "
            f"(~{wake_preroll_seconds:.2f}s) prepended to each query."
        )

    # Listening window after a Maya-asked question. If the user starts
    # speaking inside this many seconds, we record their reply without
    # needing the wake word. Otherwise we play a timeout phrase and
    # drop back to wake-word-only listening.
    FOLLOWUP_TIMEOUT_SECONDS = 10.0

    def maybe_handle_followup(response_text: str) -> bool:
        """If `response_text` ends with a question, listen for a reply.

        Returns True if the user started speaking within the window
        (the caller should set `trigger_now = True` so the main loop
        immediately enters the recording path). Returns False if the
        response wasn't a question, the system was already interrupted,
        or the user stayed silent — in the silent case we play the
        timeout phrase and reset to wake-word-only listening.
        """
        if not response_text or not response_text.rstrip().endswith("?"):
            return False
        log.info(
            f"Follow-up question detected — listening for "
            f"{FOLLOWUP_TIMEOUT_SECONDS:.0f}s without wake word."
        )
        led.set_listening()
        chunks_per_sec = sample_rate / chunk_size
        max_chunks = int(FOLLOWUP_TIMEOUT_SECONDS * chunks_per_sec)
        # Reset the per-chunk HPF state so the listening window starts clean.
        recorder._noise.reset_stream()
        for _ in range(max_chunks):
            try:
                raw = stream.read(chunk_size, exception_on_overflow=False)
            except Exception as e:
                log.warning(f"Mic read failed during follow-up wait: {e}")
                break
            cleaned = recorder._noise.reduce_chunk(raw)
            if recorder._is_speech(cleaned):
                log.info("Follow-up: user replied — entering recording.")
                wake_cue.play_async()
                return True
        # No reply — play the timeout phrase and reset.
        log.info("Follow-up: no reply within window — resetting to wake word.")
        led.clear_active()
        speaker.say(phrases.FOLLOWUP_TIMEOUT)
        return False

    def handle_dj_mode() -> bool:
        """Two-turn music flow: greet, listen for song name, play it.

        Returns True if the wake word fired during music playback
        (caller should set `trigger_now`), False otherwise. The song
        name is transcribed locally with Whisper — no LLM round-trip,
        so neither the trigger phrase nor the song request reach the
        server's chat endpoint.
        """
        log.info("DJ mode activated.")
        thinking.stop()
        if not music.is_available():
            speaker.say(phrases.DJ_UNAVAILABLE)
            return False

        # Greet → switch to listening for the song.
        speaker.say(phrases.DJ_GREETING)
        led.set_listening()

        # Standard end-of-speech detection — short utterances usually.
        audio_data = recorder.record_until_silence(stream)

        led.set_thinking()

        # Local Whisper STT, kept off the LLM path entirely.
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            recorder.save_wav(audio_data, tmp_path)
            song_text = transcriber.transcribe(tmp_path) or ""
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

        song = song_text.strip(" \t.,!?:;-")
        if not song:
            log.info("DJ: no song name heard.")
            led.clear_active()
            speaker.say(phrases.DJ_UNCLEAR)
            return False

        log.info(f"DJ song request: {song!r}")
        return handle_music_command(song)

    def handle_quick_reply(query_text: str) -> bool:
        """Speak a pre-cached canned reply for greetings / small talk.

        Returns True if `query_text` matched a quick-reply pattern (the
        caller should `continue` the main loop), False otherwise. Pulls
        the response out of phrases.QUICK_REPLIES so playback hits the
        on-disk WAV cache and skips the LLM/TTS round-trip entirely.
        """
        key = quick_replies.match(query_text)
        if not key:
            return False
        reply = phrases.QUICK_REPLIES.get(key)
        if not reply:
            return False
        log.info(f"Quick reply matched: '{key}' -> '{reply}'")
        thinking.stop()
        led.clear_active()
        speaker.say(reply)
        return True

    def handle_easter_egg(query_text: str) -> bool:
        """Run any easter-egg / command match for this transcript.

        Returns True if the transcript matched an easter egg (caller
        should `continue` the main loop), False otherwise. Used by
        both the streaming and batch paths so they behave identically
        — and so the streaming path can intercept the transcript and
        abort the WS connection before the server speaks an LLM reply
        that the user never asked for.
        """
        if easter_eggs.is_party(query_text):
            log.info("Easter egg: PARTY")
            thinking.stop()
            led.set_party()
            media.play("party")
            media.wait()
            led.clear_active()
            return True
        if easter_eggs.is_birthday(query_text):
            log.info("Easter egg: BIRTHDAY")
            thinking.stop()
            led.set_birthday()
            media.play("birthday")
            media.wait()
            led.clear_active()
            return True
        if easter_eggs.is_dj_request(query_text):
            nonlocal trigger_now
            if handle_dj_mode():
                # Wake-word interrupt during music — re-enter recording.
                trigger_now = True
            return True
        return False

    def handle_music_command(song_query: str) -> bool:
        """Play `song_query` from YouTube Music; return True if interrupted.

        Plays a short "now playing" announcement, kicks off mpv via the
        MusicPlayer, and parks on the wake-word interrupt loop so the
        user can stop playback or queue a new query by saying the wake
        word again.
        """
        log.info(f"[music] command: {song_query}")
        thinking.stop()
        led.set_party()
        speaker.say(f"Now playing {song_query}")
        if not music.play(song_query):
            speaker.say("Sorry, I could not find that song.")
            led.clear_active()
            return False

        def _wait_for_music():
            music.wait()

        was_int = speak_with_interrupt(
            _wait_for_music,
            stream,
            wake_detect,
            chunk_size,
            sample_rate=sample_rate,
            debug=debug_audio,
            stop_fn=music.stop,
        )
        led.clear_active()
        return was_int

    try:
        while True:
            # Defensive cleanup at the top of every iteration so a stuck
            # subprocess / leftover wait-tone from the previous turn
            # can't block the next wake-word activation. Each of these
            # is idempotent and a no-op when nothing is active.
            try:
                thinking.stop()
                music.stop()
                tts_engine.stop_playback()
            except Exception as e:
                log.debug(f"defensive cleanup raised: {e}")

            fired_model = None
            if trigger_now:
                trigger_now = False
                triggered = True
            else:
                if not _wake_log_printed:
                    log.info("Listening for wake word...")
                    _wake_log_printed = True
                try:
                    raw_chunk = stream.read(chunk_size, exception_on_overflow=False)
                except Exception as e:
                    # PyAudio buffer error / xrun — log and retry instead
                    # of crashing the main loop.
                    log.warning(f"Mic read failed: {e}; retrying.")
                    time.sleep(0.05)
                    continue
                audio_array = np.frombuffer(raw_chunk, dtype=np.int16)

                # Keep the rolling pre-roll buffer current. We store the
                # raw bytes so the recorder can clean them identically to
                # live chunks. Append BEFORE wake detection so the buffer
                # includes the chunk that fired the wake word.
                if preroll_buffer is not None:
                    preroll_buffer.append(raw_chunk)

                if debug_audio:
                    chunk_count += 1
                    if chunk_count % 25 == 0:  # ~every 2s
                        rms = np.sqrt(np.mean(audio_array.astype(np.float32) ** 2))
                        log.info(f"[debug] audio RMS={rms:.1f}")

                fired_model = wake_detect.process(audio_array, debug=debug_audio)
                triggered = fired_model is not None

            if triggered:
                # 1. Quick non-blocking chirp + BLUE LED while we record.
                _wake_log_printed = False  # re-arm idle "listening" log
                wake_cue.play_async()
                led.set_listening()

                # Snapshot the pre-roll captured during wake listening and
                # clear it so it isn't replayed on a later turn. Empty on
                # the interrupt path (trigger_now), where no chunks were
                # buffered this iteration.
                if preroll_buffer is not None:
                    preroll_chunks = list(preroll_buffer)
                    preroll_buffer.clear()
                else:
                    preroll_chunks = None

                # Dedicated DJ wake word? Skip transcription entirely
                # and jump straight into the music flow.
                if dj_wake_word and fired_model == dj_wake_word:
                    if handle_dj_mode():
                        trigger_now = True
                    continue

                # ---- Streaming path: live duplex over WebSocket ----
                # Mic frames flow up while we capture, server starts
                # speaking the reply while the LLM is still generating.
                # Falls through to the batch path on any failure.
                if streamer is not None:
                    try:
                        # Cache the transcript here so we can decide
                        # whether to short-circuit the server reply.
                        early_intercept = {"text": ""}

                        def _on_transcript(text: str):
                            # As soon as we have text, switch LED from
                            # "listening" to "thinking" briefly; the
                            # streamed audio overtakes within ~200ms.
                            led.set_thinking()
                            log.info(f"[stream] Transcription: '{text}'")
                            # If the transcript triggers a local easter
                            # egg, quick reply, or command, signal the
                            # WS layer to abort so the server doesn't
                            # keep generating an LLM reply we'll throw
                            # away.
                            if (
                                easter_eggs.is_party(text)
                                or easter_eggs.is_birthday(text)
                                or easter_eggs.is_dj_request(text)
                                or quick_replies.match(text) is not None
                            ):
                                early_intercept["text"] = text
                                return False
                            return True

                        def _on_end_of_speech():
                            # Recording is done; LLM/TTS round-trip
                            # is in progress.
                            led.set_thinking()
                            # Speak a short "Checking..." phrase BEFORE
                            # the thinking tone so the user gets a real
                            # word, not just a tone. This is the same
                            # behaviour as the batch /ask_audio path —
                            # previously only the batch path played it,
                            # so the default (streaming) path felt
                            # silent right after the user stopped talking.
                            # Cached WAV → ~10ms to start, ~1s playback.
                            # Blocks the WS recv loop for ~1s, which is
                            # fine: server packets queue in the TCP
                            # buffer and play immediately after, with
                            # no overlap against the CHECKING phrase.
                            speaker.say(
                                phrases.CHECKING[
                                    int(time.time()) % len(phrases.CHECKING)
                                ]
                            )
                            thinking.start()

                        def _on_audio_start():
                            # First audio packet from the server has
                            # arrived — kill the wait tone immediately
                            # so playback isn't muddied.
                            thinking.stop()

                        reply = streamer.converse(
                            mic_chunks=recorder.stream_until_silence(
                                stream, preroll=preroll_chunks
                            ),
                            on_transcript=_on_transcript,
                            on_end_of_speech=_on_end_of_speech,
                            on_audio_start=_on_audio_start,
                        )

                        # Caller-side abort: transcript matched a local
                        # easter egg, quick reply, or command. Run the
                        # appropriate local handler now that the WS is
                        # closed and the server is no longer speaking.
                        if reply.get("aborted"):
                            thinking.stop()
                            aborted_text = early_intercept["text"]
                            if handle_quick_reply(aborted_text):
                                continue
                            handle_easter_egg(aborted_text)
                            continue

                        # Server-side short-circuit: server detected the
                        # easter egg and skipped LLM/TTS. Same handler.
                        if reply.get("easter_egg"):
                            thinking.stop()
                            handle_easter_egg(reply["transcript"])
                            continue

                        # Server-side short-circuit for quick replies
                        # (greetings / small talk). The Pi has the
                        # response WAV cached locally, so speak from
                        # cache rather than the server-rendered audio.
                        if reply.get("quick_reply"):
                            thinking.stop()
                            if not handle_quick_reply(reply["transcript"]):
                                # Cache miss — speak the server's text.
                                fallback_text = reply.get("response") or ""
                                if fallback_text:
                                    led.clear_active()
                                    speaker.say(fallback_text)
                            continue

                        if reply["unsupported_language"]:
                            thinking.stop()
                            led.clear_active()
                            speaker.say(phrases.UNSUPPORTED_LANGUAGE)
                            continue
                        if reply["unclear"] or not reply["transcript"]:
                            thinking.stop()
                            led.clear_active()
                            speaker.say(phrases.UNCLEAR)
                            continue

                        query_text = reply["transcript"]

                        # Easter eggs and quick replies still apply to
                        # the streamed transcript. (Normally caught by
                        # _on_transcript above; this is a safety net
                        # for races where audio_end arrived first.)
                        if handle_quick_reply(query_text):
                            continue
                        if handle_easter_egg(query_text):
                            continue

                        thinking.stop()  # safety net if on_audio_start was missed
                        led.clear_active()
                        log.info(f"Maya says: {reply['response']}")

                        # Follow-up window: if Maya's reply asked a
                        # question, listen for the user's answer for a
                        # short time without requiring the wake word.
                        if maybe_handle_followup(reply["response"]):
                            trigger_now = True
                        continue

                    except StreamingUnavailable as e:
                        thinking.stop()  # don't let the wait tone leak into the fallback path
                        log.warning(f"Streaming failed ({e}); using /ask_audio fallback.")
                        health.check_now()
                        # fall through to batch path below

                audio_data = recorder.record_until_silence(
                    stream, preroll=preroll_chunks
                )

                # IMMEDIATE feedback: switch LED to "thinking", speak a
                # short Checking… phrase, and start the looping thinking
                # tone BEFORE STT/LLM begin. Previously the user got
                # silence + dark LED for the entire transcription window.
                led.set_thinking()
                speaker.say(phrases.CHECKING[int(time.time()) % len(phrases.CHECKING)])
                thinking.start()

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp_path = tmp.name

                try:
                    recorder.save_wav(audio_data, tmp_path)

                    # Try the remote thin-client pipeline first: STT + LLM
                    # + TTS in one round-trip on the strong server box.
                    # Local Whisper + /query stay as the offline fallback.
                    query_text = ""
                    response_text = ""
                    response_audio = b""
                    used_remote = False
                    unsupported = False

                    if remote is not None:
                        reply = None
                        try:
                            reply = remote.ask_audio(tmp_path)
                        except RemotePipelineUnavailable as e:
                            log.warning(f"Remote pipeline failed: {e} — falling back to local.")
                            health.check_now()
                        if reply is not None:
                            used_remote = True
                            unsupported = reply["unsupported_language"]
                            query_text = reply["transcript"]
                            response_text = reply["response"]
                            response_audio = reply["audio_bytes"]
                            if query_text:
                                log.info(f"[remote] Transcription: '{query_text}'")
                            # Server flagged this transcript as a local
                            # easter egg — skip LLM/TTS and run handler.
                            # The enclosing try/finally cleans up
                            # tmp_path even though we continue here.
                            server_easter_egg = reply.get("easter_egg") or ""
                            server_quick_reply = reply.get("quick_reply") or ""
                        else:
                            server_easter_egg = ""
                            server_quick_reply = ""
                    else:
                        server_easter_egg = ""
                        server_quick_reply = ""

                    if not used_remote:
                        # Local fallback path. transcribe() returns None
                        # for unsupported languages.
                        local_text = transcriber.transcribe(tmp_path)
                        if local_text is None:
                            unsupported = True
                        else:
                            query_text = local_text
                finally:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

                if unsupported:
                    thinking.stop()
                    led.clear_active()
                    speaker.say(phrases.UNSUPPORTED_LANGUAGE)
                    continue

                if not query_text:
                    thinking.stop()
                    led.clear_active()
                    speaker.say(phrases.UNCLEAR)
                    continue

                # Server already short-circuited the LLM for this
                # transcript — run the local handler directly.
                if server_easter_egg:
                    log.info(f"[remote] easter egg flagged by server: {server_easter_egg!r}")
                    thinking.stop()
                    handle_easter_egg(query_text)
                    continue

                # Server short-circuited the LLM with a quick reply.
                # Pi plays its cached WAV from the local handler.
                if server_quick_reply:
                    log.info(f"[remote] quick reply flagged by server: {server_quick_reply!r}")
                    if handle_quick_reply(query_text):
                        continue
                    # Cache miss — speak the server-provided text directly.
                    if response_text:
                        thinking.stop()
                        led.clear_active()
                        speaker.say(response_text)
                        continue

                # Quick replies (greetings / small talk) short-circuit
                # the LLM round-trip. Cached WAV plays directly from
                # the Pi.
                if handle_quick_reply(query_text):
                    continue

                # Easter eggs / commands run on the transcript regardless
                # of path (party, birthday, DJ trigger). Safety net for
                # the local-fallback path where the server didn't see
                # the audio.
                if handle_easter_egg(query_text):
                    continue

                # Local fallback path: we still need to fetch the LLM reply.
                if not used_remote:
                    log.info(f"Sending query to server: '{query_text}'")
                    response_text = server.ask(query_text)
                    if response_text.startswith("Sorry, I cannot reach the Maya server"):
                        health.check_now()

                thinking.stop()
                led.clear_active()

                # Prefer server-rendered TTS when present (already mixed,
                # already on disk over LAN — instant playback). Both
                # paths are wrapped in `speak_with_interrupt` so the
                # wake word can cut Maya off mid-response.
                def _speak_response():
                    if response_audio and tts_engine.play_wav_bytes(response_audio):
                        log.info(f"Maya says: {response_text}")
                    else:
                        speaker.say(response_text)

                was_interrupted = speak_with_interrupt(
                    _speak_response,
                    stream,
                    wake_detect,
                    chunk_size,
                    sample_rate=sample_rate,
                    debug=debug_audio,
                )

                if was_interrupted:
                    # User said the wake word mid-response — skip the
                    # idle wake-listen and re-enter the record path on
                    # the next loop iteration.
                    trigger_now = True
                elif maybe_handle_followup(response_text):
                    # Maya asked a question and the user started
                    # replying inside the follow-up window — go
                    # straight into recording.
                    trigger_now = True
                    continue


    except KeyboardInterrupt:
        log.info("Shutting down Maya client...")
        speaker.say(phrases.GOODBYE)
    finally:
        health.stop()
        media.stop()
        led.shutdown()
        # Release persistent output streams (thinking tone + WS player)
        # before tearing down PyAudio, otherwise pa.terminate() hangs
        # waiting for them.
        try:
            thinking.shutdown()
        except Exception:
            pass
        if streamer is not None:
            try:
                streamer.shutdown()
            except Exception:
                pass
        stream.stop_stream()
        stream.close()
        pa.terminate()
        speaker.cleanup()


if __name__ == "__main__":
    main()
