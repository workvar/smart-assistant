#!/usr/bin/env python3
"""
Wake Word Trainer — phrase-agnostic
====================================
Trains a custom openWakeWord-compatible ONNX model for any short phrase
or set of sound-alike phrases ("Hello Milli / Hi Milly / Hello Mille",
"Hello John", "Hey Computer", etc.) using:
  1. Positive samples: TTS across several voices and rates, plus any real
     recordings you supply, all augmented (see wake_augment.py)
  2. Negative samples: SPEECH — phonetic near-misses, generic spoken
     phrases, and real room audio (see wake_negatives.py)
  3. openWakeWord's own audio embedding model (Google speech_embedding) as features
  4. A scikit-learn LogisticRegression exported to a hand-crafted ONNX graph

No PyTorch required. Runs in a few minutes on CPU.

WHAT CHANGED AND WHY
--------------------
The earlier version of this script built its negative class purely from
silence and pink noise. That trains the classifier to separate speech from
non-speech, which it can do almost perfectly while still being unable to
tell "Hello Maya" from "Hello Mary" or from any other sentence. The result
is a model that fires on passing conversation and, once the threshold is
raised to stop that, misses the real wake word. Both symptoms come from the
same cause.

Negatives are now dominated by speech, positives are augmented to resemble a
real room rather than a clean render, and both classes accept real recorded
audio, which outperforms everything synthetic.

Usage:
    # Train default ("Hello Milli" + sound-alike variants)
    python train_wake_word.py

    # Train a single custom phrase
    python train_wake_word.py --phrase "Hello John" --output hello_john.onnx

    # Train on multiple sound-alike phrases at once (comma-separated)
    python train_wake_word.py \
        --phrase "Hello Milli,Hi Milly,Hello Mille,Hi Milli" \
        --output hello_milli.onnx

    # RECOMMENDED — train with real audio. This is what actually fixes
    # accuracy; everything else is a substitute for it.
    #   real_positives/  : 30-50 WAVs of different people saying the phrase,
    #                      recorded on the Pi's own mic, from where visitors
    #                      actually stand.
    #   room_audio/      : a few minutes of the foyer with people talking and
    #                      NOT saying the wake phrase.
    python train_wake_word.py \
        --phrase "Hello Maya,Hi Maya" \
        --real-positives ./real_positives \
        --negative-audio ./room_audio \
        --output hello_maya.onnx

    # Re-test an existing model
    python train_wake_word.py --output hello_john.onnx --test-only

After training update config.ini:
    [WAKE_WORD]
    # Multiple models can be listed comma-separated.
    model = ./hello_milli.onnx, ./hello_john.onnx
    inference_framework = onnx
    threshold = 0.3
"""

# PEP 563. The Pi's venv runs Python 3.9, where `list | None` in a signature
# is evaluated at def time and raises TypeError. This makes every annotation
# in the file a string instead, so the modern syntax is safe here.
from __future__ import annotations

import argparse
import os
import sys
import time
import wave
from pathlib import Path

# IMPORTANT: tune the host (set BLAS thread caps on Pi) BEFORE importing
# numpy / scipy / sklearn / onnxruntime — those libs read the env vars once
# at import time.
from persona import get_profile
from platform_check import apply_pi_runtime_tuning, make_ort_session_options
_HOST_CFG = apply_pi_runtime_tuning()

import numpy as np

# ---------------------------------------------------------------------------
# Constants matching openWakeWord's pipeline
# ---------------------------------------------------------------------------
SAMPLE_RATE = 16000
CHUNK       = 1280          # 80 ms @ 16 kHz (required by openWakeWord)
N_FRAMES    = 16            # feature frames fed to classifier (16 × 80 ms = 1.28 s)
EMBED_DIM   = 96            # openWakeWord Google speech_embedding dimension
FEATURE_DIM = N_FRAMES * EMBED_DIM   # 1536


# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
def check_deps():
    missing = []
    for pkg in ["pyttsx3", "numpy", "sklearn", "onnx", "onnxruntime", "scipy"]:
        try:
            __import__(pkg if pkg != "sklearn" else "sklearn")
        except ImportError:
            missing.append(pkg)
    if missing:
        print("Missing packages. Install with:")
        print(f"  pip install {' '.join(missing)}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# WAV helpers
# ---------------------------------------------------------------------------
def write_wav(path: Path, pcm: np.ndarray):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.astype(np.int16).tobytes())


def read_wav_mono16k(path: str) -> np.ndarray:
    import scipy.io.wavfile as wf
    sr, data = wf.read(path)
    if data.ndim > 1:
        data = data[:, 0]
    if data.dtype != np.int16:
        if np.issubdtype(data.dtype, np.floating):
            data = (data * 32767).clip(-32768, 32767).astype(np.int16)
        else:
            data = data.astype(np.int16)
    if sr != SAMPLE_RATE:
        from scipy.signal import resample
        data = resample(data, int(len(data) * SAMPLE_RATE / sr)).astype(np.int16)
    return data


# ---------------------------------------------------------------------------
# Generate positive TTS samples
# ---------------------------------------------------------------------------
def _say_macos(text: str, out_path: Path, voice: str = "", rate: int = 0):
    """Use macOS `say` command to generate a 16 kHz mono WAV. Fast and reliable."""
    import subprocess, tempfile
    aiff = out_path.with_suffix(".aiff")
    cmd = ["say", "-o", str(aiff)]
    if voice:
        cmd += ["-v", voice]
    if rate:
        cmd += ["-r", str(rate)]
    cmd.append(text)
    subprocess.run(cmd, check=True, capture_output=True)
    # Convert AIFF → 16 kHz mono WAV
    subprocess.run(
        ["afconvert", str(aiff), "-f", "WAVE", "-d", "LEI16@16000",
         "-c", "1", str(out_path)],
        check=True, capture_output=True,
    )
    aiff.unlink(missing_ok=True)


def _tts_render(out_dir: Path, phrases: list, n: int, prefix: str) -> list:
    """Render `n` TTS clips cycling through `phrases`, voices and rates."""
    import platform
    out_dir.mkdir(parents=True, exist_ok=True)

    rates = [110, 130, 150, 170, 190, 210]
    mac_voices = ["Samantha", "Alex", "Victoria", "Karen", "Moira", "Fiona"]

    files = []
    for i in range(n):
        out = out_dir / f"{prefix}_{i:04d}.wav"
        text = phrases[i % len(phrases)]
        rate = rates[i % len(rates)]
        try:
            if platform.system() == "Darwin":
                _say_macos(text, out, voice=mac_voices[i % len(mac_voices)], rate=rate)
            else:
                import pyttsx3
                engine = pyttsx3.init()
                engine.setProperty("rate", rate)
                engine.save_to_file(text, str(out))
                engine.runAndWait()
        except Exception as e:
            print(f"  WARNING: {prefix} sample {i} failed ({e}) — skipping")
            continue

        if out.exists() and out.stat().st_size > 1000:
            files.append(out)
            if (i + 1) % 25 == 0:
                print(f"  {prefix} {i+1}/{n}")
        else:
            print(f"  WARNING: {prefix} sample {i} not saved — skipping")
    return files


def load_audio_dir(directory) -> list:
    """Load every WAV under `directory` as 16 kHz mono int16.

    Used for real recorded positives, real recorded negatives, and
    background noise beds. Returns [] when the directory is absent.
    """
    if not directory:
        return []
    d = Path(directory)
    if not d.is_dir():
        print(f"  WARNING: audio dir not found: {d}")
        return []
    clips = []
    for f in sorted(d.rglob("*.wav")):
        try:
            clips.append(read_wav_mono16k(str(f)))
        except Exception as e:
            print(f"  WARNING: could not read {f.name} ({e})")
    print(f"  loaded {len(clips)} clip(s) from {d}")
    return clips


def _write_augmented(clips: list, out_dir: Path, prefix: str,
                     factor: int, rng, backgrounds: list) -> list:
    """Expand each clip into `factor` augmented variants on disk."""
    from wake_augment import augment_many

    out_dir.mkdir(parents=True, exist_ok=True)
    files, idx = [], 0
    for pcm in clips:
        for variant in augment_many(pcm, rng, factor, backgrounds):
            out = out_dir / f"{prefix}_{idx:05d}.wav"
            write_wav(out, variant)
            files.append(out)
            idx += 1
    return files


def generate_positive_samples(out_dir: Path, n: int = 60,
                              phrase: "str | list[str]" = "Hello Milli",
                              augment_factor: int = 6,
                              backgrounds: list | None = None,
                              real_dir=None,
                              seed: int = 1234) -> list:
    """Build the positive set: TTS + any real recordings, all augmented.

    Real recordings of the actual phrase, captured on the actual microphone
    in the actual room, are worth far more than any amount of TTS. Pass them
    via `--real-positives`. Fifty of those beats a thousand synthetic clips.
    """
    base_phrases = [phrase] if isinstance(phrase, str) else list(phrase)

    # Casing/punctuation variants nudge the TTS into different prosody.
    phrases = []
    for p in base_phrases:
        phrases.extend([
            p,
            p.lower(),
            p + ".",
            p + "?",
            p.replace(" ", ", ", 1) if " " in p else p,
        ])

    raw_dir = out_dir / "raw"
    tts_files = _tts_render(raw_dir, phrases, n, "pos")
    clips = [read_wav_mono16k(str(f)) for f in tts_files]

    real = load_audio_dir(real_dir)
    if real:
        print(f"  + {len(real)} real recorded positive(s) — these carry the most weight")
        # Weight real recordings up: they are the only samples that reflect
        # the true microphone, room and speakers.
        clips.extend(real * 3)

    if len(clips) < 5:
        return []

    rng = np.random.default_rng(seed)
    files = _write_augmented(clips, out_dir, "pos", augment_factor, rng, backgrounds)
    print(f"Positive set: {len(clips)} source clip(s) → {len(files)} augmented samples.")
    return files


# ---------------------------------------------------------------------------
# Generate negative samples — SPEECH-dominated, not silence
# ---------------------------------------------------------------------------
def generate_negative_samples(out_dir: Path, n: int = 300,
                              wake_phrases: list | None = None,
                              backgrounds: list | None = None,
                              real_dir=None,
                              augment_factor: int = 3,
                              noise_fraction: float = 0.15,
                              seed: int = 42) -> list:
    """Build the negative set.

    See wake_negatives.py for why this must be dominated by speech. Briefly:
    training the negative class on silence teaches "speech vs. silence", not
    "the wake phrase vs. everything else", and produces a model that fires on
    conversation while missing the actual wake word.
    """
    from wake_negatives import GENERIC_NEGATIVES, near_miss_phrases, noise_clips, summarise

    rng = np.random.default_rng(seed)
    counts = {}

    # --- 1. phonetic near-misses: the confusions that actually cost you ---
    near = near_miss_phrases(wake_phrases or [])
    n_near = int(n * 0.35)
    near_files = _tts_render(out_dir / "raw", near or GENERIC_NEGATIVES, n_near, "neg_near")
    counts["near_miss"] = len(near_files)
    if near:
        print(f"  near-miss phrases: {', '.join(near[:8])}"
              + (f" (+{len(near) - 8} more)" if len(near) > 8 else ""))

    # --- 2. generic speech ---
    n_generic = int(n * 0.35)
    generic_files = _tts_render(out_dir / "raw", GENERIC_NEGATIVES, n_generic, "neg_gen")
    counts["generic_speech"] = len(generic_files)

    clips = [read_wav_mono16k(str(f)) for f in near_files + generic_files]

    # --- 3. real recorded audio from the deployment room (best of all) ---
    real = load_audio_dir(real_dir)
    if real:
        # Slice long recordings into utterance-length windows.
        for pcm in real:
            win = int(2.5 * SAMPLE_RATE)
            for s in range(0, max(1, len(pcm) - win), win):
                clips.append(pcm[s : s + win])
        counts["real_room"] = len(clips) - counts["near_miss"] - counts["generic_speech"]
        print(f"  + real room audio sliced into {counts['real_room']} window(s)")
    else:
        print("  NOTE: no --negative-audio given. A few minutes of real audio "
              "from the room where Maya runs is the highest-value thing you "
              "can add to this training set.")

    rng_aug = np.random.default_rng(seed + 1)
    files = _write_augmented(clips, out_dir, "neg", augment_factor, rng_aug, backgrounds)

    # --- 4. a minority share of silence/noise ---
    n_noise = max(1, int(len(files) * noise_fraction))
    noise_dir = out_dir
    noise_dir.mkdir(parents=True, exist_ok=True)
    for i, pcm in enumerate(noise_clips(rng, n_noise)):
        out = noise_dir / f"neg_noise_{i:05d}.wav"
        write_wav(out, pcm)
        files.append(out)
    counts["silence_noise"] = n_noise

    print(f"Negative set: {len(files)} samples — {summarise(counts)}")
    return files


# ---------------------------------------------------------------------------
# Feature extraction using openWakeWord's streaming preprocessor
# ---------------------------------------------------------------------------
def extract_features_from_file(wav_path: str, preprocessor) -> np.ndarray:
    """
    Feed audio through openWakeWord's streaming preprocessor.
    Returns an array of shape (T, N_FRAMES, EMBED_DIM) where each row is
    one get_features(N_FRAMES) snapshot — one per 80 ms chunk processed.
    """
    audio   = read_wav_mono16k(wav_path)
    n_chunks = len(audio) // CHUNK
    if n_chunks < N_FRAMES:
        # Pad so we get at least N_FRAMES chunks
        pad   = np.zeros(CHUNK * (N_FRAMES - n_chunks + 1), dtype=np.int16)
        audio = np.concatenate([audio, pad])
        n_chunks = len(audio) // CHUNK

    preprocessor.reset()
    snapshots = []
    for k in range(n_chunks):
        chunk = audio[k * CHUNK: (k + 1) * CHUNK]
        preprocessor(chunk)                        # feeds _streaming_features
        feats = preprocessor.get_features(N_FRAMES)   # (1, N_FRAMES, EMBED_DIM)
        snapshots.append(feats[0])                    # (N_FRAMES, EMBED_DIM)

    return np.array(snapshots, dtype=np.float32)   # (T, N_FRAMES, EMBED_DIM)


def build_dataset(pos_files: list, neg_files: list, preprocessor,
                  pos_snapshots: int = 3):
    """Build (X, y) where X has shape (N, FEATURE_DIM).

    `pos_snapshots` controls how many consecutive snapshots are taken from
    the end of each positive clip. Taking only the final one (the old
    behaviour) yields exactly one training row per file and makes the model
    brittle about *when* in the frame the phrase completes — live audio
    never aligns as neatly as a rendered file. Taking the last few teaches
    it that the phrase has just finished across a small window of offsets,
    which is what the runtime actually sees.
    """
    X_pos, X_neg = [], []

    print("Extracting features from positive samples...")
    for f in pos_files:
        snaps = extract_features_from_file(str(f), preprocessor)
        for s in snaps[-pos_snapshots:]:
            X_pos.append(s.flatten())

    print("Extracting features from negative samples...")
    for f in neg_files:
        snaps = extract_features_from_file(str(f), preprocessor)
        # Take every other snapshot to get varied negatives
        for s in snaps[::2]:
            X_neg.append(s.flatten())

    X_pos = np.array(X_pos, dtype=np.float32)
    X_neg = np.array(X_neg, dtype=np.float32)

    # Balance: at most 8× more negatives than positives. Higher than the old
    # 5× because the negatives are now informative speech rather than
    # silence — there is real signal in keeping more of them.
    if len(X_neg) > len(X_pos) * 8:
        idx   = np.random.default_rng(0).choice(len(X_neg), len(X_pos) * 8, replace=False)
        X_neg = X_neg[idx]

    X = np.vstack([X_pos, X_neg])
    y = np.array([1] * len(X_pos) + [0] * len(X_neg))
    print(f"Dataset: {len(X_pos)} positive, {len(X_neg)} negative windows")
    return X, y


# ---------------------------------------------------------------------------
# Train sklearn model
# ---------------------------------------------------------------------------
def train_classifier(X: np.ndarray, y: np.ndarray):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import Pipeline
    from sklearn.model_selection import cross_val_score

    pipe = Pipeline([
        ("scaler", StandardScaler()),
        ("clf",    LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")),
    ])

    scores = cross_val_score(pipe, X, y, cv=min(3, y.sum()), scoring="f1")
    print(f"Cross-val F1: {scores.mean():.3f} ± {scores.std():.3f}")

    pipe.fit(X, y)
    preds = pipe.predict(X)
    print(f"Train accuracy : {(preds == y).mean():.3f}")
    print(f"Train recall   : {((preds == 1) & (y == 1)).sum() / (y == 1).sum():.3f}")

    return pipe


# ---------------------------------------------------------------------------
# Export to ONNX (hand-crafted graph, no skl2onnx)
# Input:  (1, N_FRAMES, EMBED_DIM)  float32
# Output: (1, 1)                    float32  probability of wake word
# ---------------------------------------------------------------------------
def export_onnx(pipe, output_path: Path, graph_name: str = "wake_word"):
    import onnx
    from onnx import helper, TensorProto, numpy_helper

    scaler = pipe.named_steps["scaler"]
    clf    = pipe.named_steps["clf"]

    mean_   = scaler.mean_.astype(np.float32)          # (FEATURE_DIM,)
    scale_  = scaler.scale_.astype(np.float32)         # (FEATURE_DIM,)
    coef_   = clf.coef_.astype(np.float32)             # (1, FEATURE_DIM)
    inter_  = clf.intercept_.astype(np.float32)        # (1,)

    # ONNX initializers (constants)
    def init(name, arr):
        return numpy_helper.from_array(arr, name=name)

    inits = [
        init("shape_flat",  np.array([-1, FEATURE_DIM], dtype=np.int64)),
        init("shape_out",   np.array([-1, 1],            dtype=np.int64)),
        init("scaler_mean", mean_),
        init("scaler_std",  scale_),
        init("coef",        coef_.T),     # (FEATURE_DIM, 1)
        init("intercept",   inter_),      # (1,)
    ]

    # Nodes
    nodes = [
        # Flatten (1,16,96) → (1,1536)
        helper.make_node("Reshape",  ["x",         "shape_flat"], ["x_flat"]),
        # Standard scale
        helper.make_node("Sub",      ["x_flat",    "scaler_mean"], ["x_sub"]),
        helper.make_node("Div",      ["x_sub",     "scaler_std"],  ["x_norm"]),
        # Linear: (1,1536) @ (1536,1) + (1,) → (1,1)
        helper.make_node("MatMul",   ["x_norm",    "coef"],        ["logit_raw"]),
        helper.make_node("Add",      ["logit_raw", "intercept"],   ["logit"]),
        # Sigmoid → probability
        helper.make_node("Sigmoid",  ["logit"],                    ["prob_flat"]),
        # Reshape to (1, 1) as expected by openWakeWord
        helper.make_node("Reshape",  ["prob_flat", "shape_out"],   ["output"]),
    ]

    graph = helper.make_graph(
        nodes,
        graph_name,
        [helper.make_tensor_value_info("x",      TensorProto.FLOAT, [1, N_FRAMES, EMBED_DIM])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 1])],
        initializer=inits,
    )

    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)

    # Quick sanity check (use host-tuned session options on Pi)
    import onnxruntime as ort
    sess    = ort.InferenceSession(model.SerializeToString(),
                                   sess_options=make_ort_session_options(_HOST_CFG))
    dummy   = np.zeros((1, N_FRAMES, EMBED_DIM), dtype=np.float32)
    result  = sess.run(None, {"x": dummy})
    assert result[0].shape == (1, 1), f"Unexpected output shape: {result[0].shape}"
    print(f"ONNX sanity check passed. Silence score: {result[0][0][0]:.4f}")

    with open(str(output_path), "wb") as f:
        f.write(model.SerializeToString())
    print(f"Saved: {output_path}")


# ---------------------------------------------------------------------------
# Live test
# ---------------------------------------------------------------------------
def test_model(model_path: str, threshold: float = 0.5, duration: int = 30,
               phrase: str = "the wake word"):
    import pyaudio
    from openwakeword.model import Model

    print(f"\nListening for '{phrase}' for {duration}s — say it now!")
    print("(Ctrl-C to stop early)\n")

    m      = Model(wakeword_models=[model_path],
                   inference_framework=_HOST_CFG["inference_framework"])
    pa     = pyaudio.PyAudio()
    stream = pa.open(rate=SAMPLE_RATE, channels=1, format=pyaudio.paInt16,
                     input=True, frames_per_buffer=CHUNK)
    start  = time.time()
    try:
        while time.time() - start < duration:
            chunk = stream.read(CHUNK, exception_on_overflow=False)
            arr   = np.frombuffer(chunk, dtype=np.int16)
            preds = m.predict(arr)
            for name, conf in preds.items():
                if conf > 0.1:
                    tag = " *** DETECTED ***" if conf >= threshold else ""
                    print(f"  {name}: {conf:.3f}{tag}")
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop_stream()
        stream.close()
        pa.terminate()
    print("\nTest complete.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Train a custom wake-word model")
    parser.add_argument("--phrase",        default=",".join(get_profile().wake.phrases),
                        help=('Wake phrase(s) to train on. Comma-separate '
                              'multiple sound-alike phrases to train one model '
                              'on all of them. Example: '
                              '--phrase "Hello Milli,Hi Milly"'))
    parser.add_argument("--output",        default=None,
                        help="Output .onnx path. Defaults to <phrase_snake_case>.onnx")
    parser.add_argument("--n-positive",    type=int, default=60,
                        help="TTS source clips of the wake phrase (before augmentation)")
    parser.add_argument("--n-negative",    type=int, default=300,
                        help="TTS source clips of non-wake speech (before augmentation)")
    parser.add_argument("--samples-dir",   default=None,
                        help="Sample staging dir. Default: wake_word_samples/<phrase>")
    parser.add_argument("--threshold",     type=float, default=0.3)

    # --- data quality options: this is where accuracy actually comes from ---
    parser.add_argument("--real-positives", default=None,
                        help=("Directory of WAVs of real people saying the wake "
                              "phrase, recorded on the Pi's own microphone. "
                              "Even 30-50 of these beats any amount of TTS."))
    parser.add_argument("--negative-audio", default=None,
                        help=("Directory of WAVs of real speech/room audio that is "
                              "NOT the wake phrase — ideally recorded in the room "
                              "where Maya runs. The single most valuable input."))
    parser.add_argument("--background-audio", default=None,
                        help=("Directory of WAVs of room tone / crowd noise, mixed "
                              "under both classes at random SNR."))
    parser.add_argument("--augment", type=int, default=6,
                        help="Augmented variants generated per positive source clip")
    parser.add_argument("--augment-negative", type=int, default=3,
                        help="Augmented variants generated per negative source clip")
    parser.add_argument("--test-only",     action="store_true")
    parser.add_argument("--test-duration", type=int, default=30)
    args = parser.parse_args()

    check_deps()

    # Split comma-separated phrases into a list (single phrase still works).
    phrase_list = [p.strip() for p in args.phrase.split(",") if p.strip()]
    primary_phrase = phrase_list[0]

    # Default output / samples dir derived from the FIRST phrase so training
    # multiple wake words doesn't overwrite the previous one's data.
    slug = primary_phrase.lower().replace(".", "")
    slug = "_".join(slug.split())
    # With no --phrase given we are training the profile's own wake word,
    # so the output must be the file name the client expects.
    profile_default = args.phrase == ",".join(get_profile().wake.phrases)
    default_output = get_profile().wake.model_file if profile_default else f"{slug}.onnx"
    output_path = Path(args.output or default_output)
    samples_dir = Path(args.samples_dir or f"wake_word_samples/{slug}")

    if args.test_only:
        if not output_path.exists():
            print(f"Model not found: {output_path}")
            sys.exit(1)
        test_model(str(output_path), threshold=args.threshold,
                   duration=args.test_duration, phrase=" / ".join(phrase_list))
        return

    print("=== Step 0: Loading background audio ===")
    backgrounds = load_audio_dir(args.background_audio)

    print(f"\n=== Step 1: Building positive set for {phrase_list} ===")
    pos_files = generate_positive_samples(
        samples_dir / "positive",
        n=args.n_positive,
        phrase=phrase_list,
        augment_factor=args.augment,
        backgrounds=backgrounds,
        real_dir=args.real_positives,
    )
    if len(pos_files) < 5:
        print("ERROR: too few positive samples. Check TTS setup.")
        sys.exit(1)

    print("\n=== Step 2: Building negative set (speech-dominated) ===")
    neg_files = generate_negative_samples(
        samples_dir / "negative",
        n=args.n_negative,
        wake_phrases=phrase_list,
        backgrounds=backgrounds,
        real_dir=args.negative_audio,
        augment_factor=args.augment_negative,
    )

    print("\n=== Step 3: Loading openWakeWord embedding model ===")
    from openwakeword.utils import AudioFeatures
    preprocessor = AudioFeatures(inference_framework=_HOST_CFG["inference_framework"])

    print("\n=== Step 4: Extracting features ===")
    X, y = build_dataset(pos_files, neg_files, preprocessor)

    print("\n=== Step 5: Training classifier ===")
    pipe = train_classifier(X, y)

    print("\n=== Step 6: Exporting to ONNX ===")
    export_onnx(pipe, output_path, graph_name=slug)

    abs_path = output_path.resolve()
    print("\n" + "=" * 55)
    print("Done! Update config.ini:")
    print(f"  [WAKE_WORD]")
    print(f"  model = {abs_path}    # add to the comma-separated list")
    print(f"  inference_framework = onnx")
    print(f"  threshold = {args.threshold}")
    print(f"  # The model fires under the name {slug!r} (filename stem).")
    print("=" * 55)

    ans = input("\nTest the model now? (y/N): ").strip().lower()
    if ans == "y":
        test_model(str(output_path), threshold=args.threshold,
                   duration=args.test_duration, phrase=args.phrase)


if __name__ == "__main__":
    main()
