#!/usr/bin/env python3
"""
Maya Audio Device Lister
========================
Run this to find the correct microphone index for your system.
Then set it in config.ini under [AUDIO] device_index = N

Usage:
    python list_devices.py
    python list_devices.py --test N    # records 3 seconds from device N
"""

import argparse
import sys
import wave
import tempfile
import os


def list_devices():
    try:
        import pyaudio
    except ImportError:
        print("PyAudio not installed. Run install.sh / install.bat first.")
        sys.exit(1)

    pa = pyaudio.PyAudio()

    try:
        default_in  = pa.get_default_input_device_info()
        default_out = pa.get_default_output_device_info()
        default_in_idx  = default_in.get("index", -1)
        default_out_idx = default_out.get("index", -1)
    except OSError:
        default_in_idx = default_out_idx = -1

    print()
    print("=" * 60)
    print("  Available Audio Devices")
    print("=" * 60)

    input_devices  = []
    output_devices = []

    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        name         = info.get("name", "Unknown")
        max_in       = info.get("maxInputChannels", 0)
        max_out      = info.get("maxOutputChannels", 0)
        sample_rate  = int(info.get("defaultSampleRate", 0))

        if max_in > 0:
            input_devices.append((i, name, max_in, sample_rate))
        if max_out > 0:
            output_devices.append((i, name, max_out, sample_rate))

    print()
    print("  INPUT devices (microphones):")
    print("  " + "-" * 56)
    if input_devices:
        for idx, name, ch, sr in input_devices:
            marker = "  <-- SYSTEM DEFAULT" if idx == default_in_idx else ""
            print(f"  [{idx:2d}]  {name:<38}  {ch}ch  {sr}Hz{marker}")
    else:
        print("  No input devices found. Check your microphone connection.")

    print()
    print("  OUTPUT devices (speakers):")
    print("  " + "-" * 56)
    if output_devices:
        for idx, name, ch, sr in output_devices:
            marker = "  <-- SYSTEM DEFAULT" if idx == default_out_idx else ""
            print(f"  [{idx:2d}]  {name:<38}  {ch}ch  {sr}Hz{marker}")
    else:
        print("  No output devices found.")

    print()
    print("=" * 60)
    print("  Set your microphone index in config.ini:")
    print("    [AUDIO]")
    print("    device_index = N    # replace N with index from above")
    print("    device_index = -1   # to use the system default")
    print()
    print("  Test a specific device:  python list_devices.py --test N")
    print("=" * 60)
    print()

    pa.terminate()
    return input_devices


def test_device(device_index: int, duration: int = 3):
    """Record `duration` seconds from device and play it back."""
    try:
        import pyaudio
        import numpy as np
    except ImportError:
        print("PyAudio / numpy not installed. Run install.sh / install.bat first.")
        sys.exit(1)

    RATE   = 16000
    CHUNK  = 1024
    FORMAT = pyaudio.paInt16
    CH     = 1

    pa = pyaudio.PyAudio()

    try:
        info = pa.get_device_info_by_index(device_index)
        print(f"\nTesting device [{device_index}]: {info['name']}")
    except OSError:
        print(f"Device index {device_index} not found.")
        pa.terminate()
        sys.exit(1)

    print(f"Recording {duration}s of audio... speak into your mic!")
    frames = []

    try:
        stream = pa.open(
            format=FORMAT, channels=CH, rate=RATE,
            input=True, input_device_index=device_index,
            frames_per_buffer=CHUNK,
        )
        for _ in range(0, int(RATE / CHUNK * duration)):
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
        stream.stop_stream()
        stream.close()
    except OSError as e:
        print(f"Error opening device: {e}")
        pa.terminate()
        sys.exit(1)

    # Calculate RMS to check if mic is picking up audio
    raw = b"".join(frames)
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    rms = np.sqrt(np.mean(arr ** 2))
    print(f"Average RMS level: {rms:.1f}  (>200 means the mic is working well)")

    if rms < 50:
        print("WARNING: Very low audio level. Check that the correct mic is selected and not muted.")
    elif rms < 200:
        print("Audio level is a bit low. You may need to increase mic gain in system settings.")
    else:
        print("Audio level looks good!")

    # Save to temp WAV and play back
    tmp_path = tempfile.mktemp(suffix=".wav")
    with wave.open(tmp_path, "wb") as wf:
        wf.setnchannels(CH)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(raw)

    print(f"Saved recording to: {tmp_path}")
    print("Playing back through default output...")

    try:
        play_stream = pa.open(
            format=FORMAT, channels=CH, rate=RATE,
            output=True, frames_per_buffer=CHUNK,
        )
        with wave.open(tmp_path, "rb") as wf:
            data = wf.readframes(CHUNK)
            while data:
                play_stream.write(data)
                data = wf.readframes(CHUNK)
        play_stream.stop_stream()
        play_stream.close()
        print("Playback complete.")
    except Exception as e:
        print(f"Playback error: {e}")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    pa.terminate()


def main():
    parser = argparse.ArgumentParser(description="List and test audio devices for Maya")
    parser.add_argument("--test", type=int, metavar="N",
                        help="Record and play back 3 seconds from device index N")
    parser.add_argument("--duration", type=int, default=3,
                        help="Recording duration in seconds for --test (default: 3)")
    args = parser.parse_args()

    if args.test is not None:
        test_device(args.test, duration=args.duration)
    else:
        list_devices()


if __name__ == "__main__":
    main()
