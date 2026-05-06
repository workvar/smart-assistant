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
import wave
from pathlib import Path

import threading

import numpy as np
import pyaudio
import requests

# Optional: WebRTC VAD gives much more reliable speech-end detection
# than an RMS floor under any kind of background noise. Falls back to
# RMS if the library isn't installed.
try:
    import webrtcvad
    _VAD_AVAILABLE = True
except ImportError:
    _VAD_AVAILABLE = False

import phrases
import tts as tts_engine  # local module: Piper if available, pyttsx3 fallback
import audio_output
import easter_eggs
from audio_cue import WakeCue
from audio_stream import MicrophoneStream
from led_controller import LEDController
from media_player import MediaPlayer
from phrase_cache import PhraseCache
from server_health import ServerHealthMonitor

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
        """Load pre-rendered phrases from the persistent cache.

        Rendering is now done out-of-band by `prerender_voices.py`, so
        startup just maps phrases → existing WAV files. Phrases that
        don't yet have a cached file fall through to live TTS at use
        time — annoying but not fatal. Run `prerender_voices.sh` to
        regenerate the cache after editing phrases.py.
        """
        loaded = self._cache.load_existing(phrase_list)
        total = sum(1 for p in phrase_list if p)
        if loaded < total:
            log.warning(
                f"Phrase cache incomplete: {loaded}/{total} phrases ready. "
                f"Missing phrases will use live TTS (slow). "
                f"Run ./prerender_voices.sh to fix."
            )
        else:
            log.info(f"Phrase cache: {loaded}/{total} phrases ready.")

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
# Audio recorder
# ---------------------------------------------------------------------------
class AudioRecorder:
    """Records mic audio until the user has been silent for `silence_duration`
    seconds, OR until `max_record_seconds` (safety net) — whichever comes
    first. Speech detection uses WebRTC VAD when available, RMS otherwise.
    """

    # 20 ms VAD frame; at 16 kHz that's 320 samples = 640 bytes int16.
    _VAD_FRAME_MS = 20
    # Require at least this much detected speech before silence is allowed
    # to end the recording. Stops a single cough or door-slam from passing
    # for "user spoke and is now done".
    _MIN_SPEECH_SECONDS = 0.2

    def __init__(self, sample_rate: int, channels: int, chunk_size: int,
                 silence_threshold: float, silence_duration: float,
                 max_record_seconds: float, vad_aggressiveness: int = 2):
        self.sample_rate = sample_rate
        self.channels = channels
        self.chunk_size = chunk_size
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.max_record_seconds = max_record_seconds

        self._vad_frame_samples = int(sample_rate * self._VAD_FRAME_MS / 1000)
        if _VAD_AVAILABLE:
            self._vad = webrtcvad.Vad(max(0, min(3, vad_aggressiveness)))
            log.info(
                f"Speech-end detection: WebRTC VAD "
                f"(aggressiveness={vad_aggressiveness}, "
                f"tail-silence={silence_duration:.1f}s)"
            )
        else:
            self._vad = None
            log.warning(
                "webrtcvad not installed — falling back to RMS-energy silence "
                "detection, which misfires under background noise. Install "
                "with: pip install webrtcvad"
            )

    # ------------------------------------------------------------------ #
    # speech / silence classification — one decision per chunk
    # ------------------------------------------------------------------ #
    def _is_speech(self, data: bytes) -> bool:
        if self._vad is not None:
            return self._is_speech_vad(data)
        return self._is_speech_rms(data)

    def _is_speech_vad(self, data: bytes) -> bool:
        """Vote across the 20 ms VAD frames packed into this chunk."""
        frame_bytes = self._vad_frame_samples * 2  # int16 = 2 bytes
        n_frames = len(data) // frame_bytes
        if n_frames == 0:
            return False
        votes = 0
        for i in range(n_frames):
            f = data[i * frame_bytes : (i + 1) * frame_bytes]
            if self._vad.is_speech(f, self.sample_rate):
                votes += 1
        return votes >= max(1, n_frames // 2)

    def _is_speech_rms(self, data: bytes) -> bool:
        a = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        return float(np.sqrt(np.mean(a ** 2))) >= self.silence_threshold

    # ------------------------------------------------------------------ #
    # main capture loop
    # ------------------------------------------------------------------ #
    def record_until_silence(self, stream: pyaudio.Stream) -> bytes:
        frames: list[bytes] = []
        chunks_per_sec    = self.sample_rate / self.chunk_size
        tail_silence      = max(1, int(self.silence_duration * chunks_per_sec))
        max_chunks        = int(self.max_record_seconds * chunks_per_sec)
        min_speech_chunks = max(1, int(self._MIN_SPEECH_SECONDS * chunks_per_sec))

        speech_chunks = 0
        silent_run    = 0

        log.info(f"Recording... (stops {self.silence_duration:.1f}s after you finish)")

        while len(frames) < max_chunks:
            data = stream.read(self.chunk_size, exception_on_overflow=False)
            frames.append(data)

            if self._is_speech(data):
                speech_chunks += 1
                silent_run = 0
            elif speech_chunks > 0:
                # Only count silence AFTER the user has started speaking,
                # so leading silence doesn't pre-fill the counter.
                silent_run += 1

            if speech_chunks >= min_speech_chunks and silent_run >= tail_silence:
                break

        duration = len(frames) / chunks_per_sec
        log.info(f"Recorded {duration:.1f}s ({len(frames)} chunks)")
        return b"".join(frames)

    @staticmethod
    def _normalize(audio_data: bytes) -> bytes:
        """Peak-normalise to ~-3.5 dBFS before saving.

        Pi mics often capture at low level; Whisper's accuracy drops fast
        below ~-12 dBFS. Boosting to a consistent target peak gives the
        decoder the dynamic range it expects without distortion.
        """
        samples = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return audio_data
        peak = float(np.max(np.abs(samples)))
        if peak < 100:           # essentially silent — leave alone
            return audio_data
        target = 22000           # ~67% of int16 max → ~-3.5 dBFS headroom
        gain = min(target / peak, 6.0)   # cap at 6× to avoid blowing up noise
        if gain <= 1.05:         # already loud enough
            return audio_data
        boosted = np.clip(samples * gain, -32768, 32767).astype(np.int16)
        return boosted.tobytes()

    def save_wav(self, audio_data: bytes, path: str):
        """Save raw PCM bytes to a WAV file (auto-gain applied)."""
        audio_data = self._normalize(audio_data)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio_data)


# ---------------------------------------------------------------------------
# Transcriber (Faster-Whisper — CPU, int8, works on all platforms)
# ---------------------------------------------------------------------------
class Transcriber:
    def __init__(self, model_size: str, language: str = ""):
        log.info(f"Loading Whisper model '{model_size}' — may take a moment on first run...")
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model_size, device="cpu", compute_type="int8")
        # Force a language to skip detection (faster + more accurate on
        # short clips). Empty string = auto-detect across en/hi.
        self.language = (language or "").strip().lower() or None
        if self.language:
            log.info(f"Whisper language pinned to '{self.language}'")
        log.info("Whisper model ready.")

    def transcribe(self, wav_path: str):
        """Transcribe audio. Returns text string, or None if language is unsupported."""
        kwargs = dict(
            beam_size=5,
            # Internal Silero VAD strips silence + non-speech (e.g. the
            # wake-cue chirp) before decoding — major accuracy win.
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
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
# Server client
# ---------------------------------------------------------------------------
class MayaServerClient:
    def __init__(self, host: str, port: int):
        self.base_url = f"http://{host}:{port}"
        self.query_url = f"{self.base_url}/query"

    def health_check(self) -> bool:
        try:
            r = requests.get(f"{self.base_url}/health", timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    def ask(self, query: str) -> str:
        try:
            resp = requests.post(
                self.query_url,
                json={"query": query},
                timeout=60,
            )
            resp.raise_for_status()
            return resp.json().get("response", "I could not get a response.")
        except requests.exceptions.ConnectionError:
            return "Sorry, I cannot reach the Maya server right now. Please check the connection."
        except requests.exceptions.Timeout:
            return "Sorry, the server took too long to respond. Please try again."
        except Exception as e:
            log.error(f"Server error: {e}")
            return "Sorry, something went wrong. Please try again."


# ---------------------------------------------------------------------------
# Thinking sound — plays a soft repeating tone while waiting for the server
# ---------------------------------------------------------------------------
class ThinkingSound:
    """Plays a gentle looping tone in a background thread while the API is processing."""

    FREQ = 220          # Hz — low, unobtrusive
    AMPLITUDE = 0.12    # 0.0–1.0
    BEEP_SECS = 0.18    # duration of each tone pulse
    PAUSE_SECS = 0.35   # silence between pulses
    SAMPLE_RATE = 16000

    def __init__(self, output_device_index: int = -1):
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._output_device_index = output_device_index

    def _generate_beep(self) -> np.ndarray:
        n = int(self.BEEP_SECS * self.SAMPLE_RATE)
        t = np.linspace(0, self.BEEP_SECS, n, dtype=np.float32)
        wave = (self.AMPLITUDE * np.sin(2 * np.pi * self.FREQ * t)).astype(np.float32)
        # Smooth fade-in / fade-out to avoid clicks
        fade = min(200, n // 4)
        wave[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        wave[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        return wave

    def _play_loop(self):
        pa = pyaudio.PyAudio()
        kwargs = dict(
            format=pyaudio.paFloat32,
            channels=1,
            rate=self.SAMPLE_RATE,
            output=True,
        )
        if self._output_device_index >= 0:
            kwargs["output_device_index"] = self._output_device_index
        stream = pa.open(**kwargs)
        beep = self._generate_beep().tobytes()
        pause_samples = int(self.PAUSE_SECS * self.SAMPLE_RATE)
        pause = np.zeros(pause_samples, dtype=np.float32).tobytes()
        try:
            while not self._stop_event.is_set():
                stream.write(beep)
                if self._stop_event.is_set():
                    break
                stream.write(pause)
        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()

    def start(self):
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._play_loop, daemon=True)
        self._thread.start()
        log.info("Thinking sound started.")

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=1.5)
            self._thread = None
        log.info("Thinking sound stopped.")


# ---------------------------------------------------------------------------
# Wake word detector
# ---------------------------------------------------------------------------
class WakeWordDetector:
    def __init__(self, model: str, threshold: float, inference_framework: str):
        log.info(f"Loading wake word model '{model}' (framework: {inference_framework})...")
        from openwakeword.model import Model as WakeWordModel
        self.model = WakeWordModel(
            wakeword_models=[model],
            inference_framework=inference_framework,
        )
        self.threshold = threshold
        log.info("Wake word model ready.")

    def process(self, audio_chunk: np.ndarray, debug: bool = False) -> bool:
        """Return True if wake word detected in this chunk."""
        predictions = self.model.predict(audio_chunk)
        for name, confidence in predictions.items():
            if debug and confidence > 0.05:
                log.info(f"[debug] wake score '{name}': {confidence:.3f}")
            if confidence >= self.threshold:
                log.info(f"Wake word detected! model='{name}' confidence={confidence:.3f}")
                self.model.reset()
                return True
        return False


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
    wake_word_model   = cfg["WAKE_WORD"]["model"]
    wake_word_thresh  = float(cfg["WAKE_WORD"]["threshold"])
    infer_fw_raw      = cfg["WAKE_WORD"].get("inference_framework", "auto")
    whisper_size      = cfg["WHISPER"]["model_size"]
    whisper_language  = cfg["WHISPER"].get("language", "").strip()
    tts_rate          = int(cfg["TTS"]["rate"])
    tts_volume        = float(cfg["TTS"]["volume"])
    silence_threshold = float(cfg["BEHAVIOR"]["silence_threshold"])
    silence_duration  = float(cfg["BEHAVIOR"]["silence_duration"])
    max_record_secs   = float(cfg["BEHAVIOR"]["max_record_seconds"])
    vad_aggressiveness = int(cfg["BEHAVIOR"].get("vad_aggressiveness", "2"))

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
    # Pre-render every fixed phrase to a WAV so each utterance during the
    # main loop is just an `aplay` call (no Piper subprocess spinup).
    speaker.prerender(phrases.all_phrases())
    thinking    = ThinkingSound(output_device_index=output_dev_index)
    recorder    = AudioRecorder(
        sample_rate=sample_rate, channels=channels, chunk_size=chunk_size,
        silence_threshold=silence_threshold, silence_duration=silence_duration,
        max_record_seconds=max_record_secs,
        vad_aggressiveness=vad_aggressiveness,
    )
    transcriber = Transcriber(model_size=whisper_size, language=whisper_language)
    server      = MayaServerClient(host=server_host, port=server_port)
    wake_detect = WakeWordDetector(
        model=wake_word_model,
        threshold=wake_word_thresh,
        inference_framework=inference_framework,
    )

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
    health = ServerHealthMonitor(
        server,
        on_change=led.set_server_reachable,
        interval_seconds=health_interval,
    )
    log.info(f"Checking Maya server at {server_host}:{server_port}...")
    health.check_now()    # initial sync — primes the LED idle state
    health.start()        # then poll every `health_interval` seconds

    # Open audio stream (pa was pre-initialised earlier for auto-detection).
    stream = open_audio_stream(pa, sample_rate, channels, chunk_size, device_index)
    wake_cue = WakeCue(pa, output_device_index=output_dev_index)

    log.info("=" * 50)
    log.info("Maya is ready. Listening for wake word...")
    log.info("=" * 50)
    speaker.say(phrases.STARTUP)

    debug_audio = os.environ.get("MAYA_DEBUG_AUDIO") == "1"
    chunk_count = 0

    try:
        while True:
            raw_chunk   = stream.read(chunk_size, exception_on_overflow=False)
            audio_array = np.frombuffer(raw_chunk, dtype=np.int16)

            if debug_audio:
                chunk_count += 1
                if chunk_count % 25 == 0:  # ~every 2s
                    rms = np.sqrt(np.mean(audio_array.astype(np.float32) ** 2))
                    log.info(f"[debug] audio RMS={rms:.1f}")

            if wake_detect.process(audio_array, debug=debug_audio):
                # 1. Quick non-blocking chirp + BLUE LED while we record.
                wake_cue.play_async()
                led.set_listening()

                audio_data = recorder.record_until_silence(stream)

                # End of speech → drop back to idle while we transcribe.
                led.clear_active()

                suffix = ".wav"
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                    tmp_path = tmp.name

                try:
                    recorder.save_wav(audio_data, tmp_path)
                    query_text = transcriber.transcribe(tmp_path)
                finally:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass  # Windows may lock the file briefly; not critical

                if query_text is None:
                    speaker.say(phrases.UNSUPPORTED_LANGUAGE)
                    continue

                if not query_text:
                    speaker.say(phrases.UNCLEAR)
                    continue

                # 2. Easter-egg detection BEFORE the server round-trip.
                if easter_eggs.is_party(query_text):
                    log.info("Easter egg: PARTY")
                    led.set_party()
                    media.play("party")
                    media.wait()
                    led.clear_active()
                    continue

                if easter_eggs.is_birthday(query_text):
                    log.info("Easter egg: BIRTHDAY")
                    led.set_birthday()
                    media.play("birthday")
                    media.wait()
                    led.clear_active()
                    continue

                # 3. Normal flow → GREEN pulse while waiting on server.
                log.info(f"Sending query to server: '{query_text}'")
                speaker.say(phrases.CHECKING[int(time.time()) % len(phrases.CHECKING)])

                led.set_thinking()
                thinking.start()
                response = server.ask(query_text)
                thinking.stop()
                led.clear_active()

                # If the request failed, it counts as an unreachable signal —
                # poke the health monitor so the LED idle goes RED right away
                # instead of waiting up to `health_interval` for the next poll.
                if response.startswith("Sorry, I cannot reach the Maya server"):
                    health.check_now()

                speaker.say(response)

                log.info("Ready. Listening for wake word...")

    except KeyboardInterrupt:
        log.info("Shutting down Maya client...")
        speaker.say(phrases.GOODBYE)
    finally:
        health.stop()
        media.stop()
        led.shutdown()
        stream.stop_stream()
        stream.close()
        pa.terminate()
        speaker.cleanup()


if __name__ == "__main__":
    main()
