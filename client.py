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

import tts as tts_engine  # local module: Piper if available, pyttsx3 fallback
from audio_stream import MicrophoneStream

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

    def say(self, text: str):
        log.info(f"Maya says: {text}")
        try:
            tts_engine.speak(text)
        except Exception as e:
            log.error(f"TTS failed: {e}")


# ---------------------------------------------------------------------------
# Audio recorder
# ---------------------------------------------------------------------------
class AudioRecorder:
    def __init__(self, sample_rate: int, channels: int, chunk_size: int,
                 silence_threshold: float, silence_duration: float,
                 max_record_seconds: float):
        self.sample_rate = sample_rate
        self.channels = channels
        self.chunk_size = chunk_size
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.max_record_seconds = max_record_seconds

    def record_until_silence(self, stream: pyaudio.Stream) -> bytes:
        """Record audio chunks until sustained silence or max duration."""
        frames = []
        silent_chunks = 0
        chunks_per_sec = self.sample_rate / self.chunk_size
        max_silent_chunks = int(self.silence_duration * chunks_per_sec)
        max_chunks = int(self.max_record_seconds * chunks_per_sec)

        log.info("Recording... (speak your question)")

        while len(frames) < max_chunks:
            data = stream.read(self.chunk_size, exception_on_overflow=False)
            frames.append(data)

            audio_array = np.frombuffer(data, dtype=np.int16).astype(np.float32)
            rms = np.sqrt(np.mean(audio_array ** 2))

            if rms < self.silence_threshold:
                silent_chunks += 1
            else:
                silent_chunks = 0

            # Only stop on silence after at least 0.5s of actual speech
            if silent_chunks >= max_silent_chunks and len(frames) > int(0.5 * chunks_per_sec):
                break

        log.info(f"Recorded {len(frames)} chunks ({len(frames) / chunks_per_sec:.1f}s)")
        return b"".join(frames)

    def save_wav(self, audio_data: bytes, path: str):
        """Save raw PCM bytes to a WAV file."""
        with wave.open(path, "wb") as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio_data)


# ---------------------------------------------------------------------------
# Transcriber (Faster-Whisper — CPU, int8, works on all platforms)
# ---------------------------------------------------------------------------
class Transcriber:
    def __init__(self, model_size: str):
        log.info(f"Loading Whisper model '{model_size}' — may take a moment on first run...")
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model_size, device="cpu", compute_type="int8")
        log.info("Whisper model ready.")

    def transcribe(self, wav_path: str):
        """Transcribe audio. Returns text string, or None if language is unsupported."""
        segments, info = self.model.transcribe(wav_path, beam_size=5)
        text = " ".join(seg.text.strip() for seg in segments).strip()
        log.info(f"Transcription ({info.language}): '{text}'")
        if info.language not in ("hi", "en"):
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

    def __init__(self):
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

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
        stream = pa.open(
            format=pyaudio.paFloat32,
            channels=1,
            rate=self.SAMPLE_RATE,
            output=True,
        )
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
    """Print all available input audio devices to help choose a mic index."""
    pa = pyaudio.PyAudio()
    print("\nAvailable audio INPUT devices:")
    print("-" * 50)
    found_any = False
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info.get("maxInputChannels", 0) > 0:
            default_marker = " <-- default" if i == pa.get_default_input_device_info().get("index") else ""
            print(f"  [{i}] {info['name']} (channels: {info['maxInputChannels']}){default_marker}")
            found_any = True
    if not found_any:
        print("  No input devices found. Check your microphone.")
    print("-" * 50)
    print("Set your chosen index in config.ini under [AUDIO] device_index = N")
    print("Use device_index = -1 to use the system default.\n")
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
    wake_word_model   = cfg["WAKE_WORD"]["model"]
    wake_word_thresh  = float(cfg["WAKE_WORD"]["threshold"])
    infer_fw_raw      = cfg["WAKE_WORD"].get("inference_framework", "auto")
    whisper_size      = cfg["WHISPER"]["model_size"]
    tts_rate          = int(cfg["TTS"]["rate"])
    tts_volume        = float(cfg["TTS"]["volume"])
    silence_threshold = float(cfg["BEHAVIOR"]["silence_threshold"])
    silence_duration  = float(cfg["BEHAVIOR"]["silence_duration"])
    max_record_secs   = float(cfg["BEHAVIOR"]["max_record_seconds"])

    inference_framework = resolve_inference_framework(infer_fw_raw)

    if args.test_tts:
        speaker = Speaker(rate=tts_rate, volume=tts_volume)
        speaker.say("Hello! I am Maya, your college receptionist. Text to speech is working correctly.")
        return

    log.info(f"Starting Maya client on {PLATFORM}")

    # Initialise components
    speaker     = Speaker(rate=tts_rate, volume=tts_volume)
    thinking    = ThinkingSound()
    recorder    = AudioRecorder(
        sample_rate=sample_rate, channels=channels, chunk_size=chunk_size,
        silence_threshold=silence_threshold, silence_duration=silence_duration,
        max_record_seconds=max_record_secs,
    )
    transcriber = Transcriber(model_size=whisper_size)
    server      = MayaServerClient(host=server_host, port=server_port)
    wake_detect = WakeWordDetector(
        model=wake_word_model,
        threshold=wake_word_thresh,
        inference_framework=inference_framework,
    )

    # Server health check
    log.info(f"Checking Maya server at {server_host}:{server_port}...")
    if server.health_check():
        log.info("Server is reachable.")
    else:
        log.warning("Server is NOT reachable. Will retry on each query.")

    # Open audio stream
    pa     = pyaudio.PyAudio()
    stream = open_audio_stream(pa, sample_rate, channels, chunk_size, device_index)

    log.info("=" * 50)
    log.info("Maya is ready. Listening for wake word...")
    log.info("=" * 50)
    speaker.say("Hello! My name is Maya and I am here to assist you. Say Hello Maya to get started.")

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
                speakGreetings = ("Yes?", "I'm listening", "Ummhmm?")
                speaker.say(speakGreetings[int(time.time()) % len(speakGreetings)])

                audio_data = recorder.record_until_silence(stream)

                # Save to a temp WAV, transcribe, then clean up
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
                    speaker.say("Sorry, I only support Hindi, English, and Hinglish. Please try again.")
                    continue

                if not query_text:
                    speaker.say("Sorry, I didn't catch that. Please try again.")
                    continue

                log.info(f"Sending query to server: '{query_text}'")
                checkingTexts = ("Let me check that for you.", "One moment please.", "I am new here, lemme find that out.", "Let me collect the information for you.")
                speaker.say(checkingTexts[int(time.time()) % len(checkingTexts)])

                thinking.start()
                response = server.ask(query_text)
                thinking.stop()

                speaker.say(response)

                log.info("Ready. Listening for wake word...")

    except KeyboardInterrupt:
        log.info("Shutting down Maya client...")
        speaker.say("Goodbye! See you around!")
    finally:
        stream.stop_stream()
        stream.close()
        pa.terminate()


if __name__ == "__main__":
    main()
