"""
Hard-negative generation for wake-word training.

This is the single most important fix to the trainer.

The previous version built its negative class entirely from silence and
pink noise. That teaches the classifier to separate *speech from non-speech* , 
a task it can solve almost perfectly while remaining useless at the task we
actually need, which is separating "Hello Smart Assistant" from every other thing a
person might say in a college foyer. A model trained that way scores high on
any speech at all, which is exactly the reported failure: it fires on
conversation and, because the threshold then has to be pushed up, misses the
real wake word.

Negatives must therefore be speech. Three sources, in descending order of
value:

  1. Real recorded audio from the deployment room (`--negative-audio DIR`).
     Nothing else comes close. A few minutes of the actual foyer with people
     talking is worth more than everything below.
  2. Phonetic near-misses auto-derived from the wake phrase. These are the
     confusions that actually cost you accuracy: "hello smart assistance", "yellow smart assistant",
     "hello start assistant", "hi smart" and so on.
  3. Generic spoken phrases, the sort of thing visitors say to a college
     receptionist. Broad coverage of ordinary speech.

Silence and noise are still included, but as a small minority share rather
than the whole class.
"""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000

# Ordinary things said near a college reception desk. Kept deliberately
# varied in length and phonetic content, the point is broad coverage of
# normal speech, not any particular sentence.
GENERIC_NEGATIVES = [
    "What are the college timings",
    "Where is the admissions office",
    "Can you tell me about the hostel fees",
    "I am here to meet the principal",
    "Is the library open today",
    "How do I get to the canteen",
    "Thank you very much",
    "Good morning everyone",
    "Excuse me, do you have a moment",
    "My name is on the list",
    "We should probably head back now",
    "Did you finish the assignment yet",
    "The bus leaves in ten minutes",
    "I think the exam is next Tuesday",
    "Let me check my phone",
    "Sorry, I did not catch that",
    "Please wait over there",
    "It is really hot in here today",
    "Have you seen my bag anywhere",
    "The wifi password is on the board",
    "Call me when you reach",
    "That sounds good to me",
    "Hello, is anyone there",
    "Hey, how are you doing",
    "Okay then, see you later",
    "One moment please",
    "What time does it close",
    "I need to submit this form",
    "Which floor is the lab on",
    "No problem at all",
]

# Substitutions used to build phonetic near-misses. Each maps a sound to
# neighbours that a weak model routinely confuses it with.
_NEAR_MISS_SUBS = {
    "hello": ["yellow", "hollow", "hell no", "halo", "hi", "hey"],
    "hi": ["high", "hey", "hello", "why"],
    "hey": ["hay", "hi", "they", "hello"],
    "smart": ["start", "smarts", "mart", "sport", "part"],
    "assistant": ["assistance", "assistants", "a system", "insistent", "consistent"],
    "john": ["joan", "jaun", "gone", "jon a", "shawn"],
    "milli": ["milly", "mealy", "billy", "silly", "mini"],
}


def _variants_for_word(word: str, confusables: dict | None = None) -> list:
    key = word.lower().strip(".,")
    extra = (confusables or {}).get(key, [])
    return list(dict.fromkeys([*_NEAR_MISS_SUBS.get(key, []), *extra]))


def near_miss_phrases(wake_phrases, confusables: dict | None = None) -> list:
    """Phonetic near-misses derived from the wake phrase(s).

    For "Hello Smart Assistant" this yields things like "yellow smart assistant",
    "hello start assistant", "hello", "smart assistant", the confusions that actually matter. Training against
    these is what teaches the model the *whole* phrase rather than one
    salient syllable.
    """
    if isinstance(wake_phrases, str):
        wake_phrases = [wake_phrases]

    # Every wake phrase, normalised. Substitutions can easily regenerate a
    # *different* wake phrase from the sound-alike set ("Hi Smart Assistant" with
    # "hi"→"hello" gives "Hello Smart Assistant"), and labelling a real wake phrase as
    # a negative would actively train the model to ignore it.
    wake_norm = {p.strip().lower() for p in wake_phrases}

    out = set()
    for phrase in wake_phrases:
        words = phrase.split()
        if not words:
            continue
        # Each word swapped for a confusable neighbour, others kept.
        for i, w in enumerate(words):
            for alt in _variants_for_word(w, confusables):
                swapped = words.copy()
                swapped[i] = alt
                out.add(" ".join(swapped))
        # Partial phrases: the model must require ALL the words, otherwise
        # saying just "hello" across the room sets it off.
        if len(words) > 1:
            for i in range(len(words)):
                out.add(words[i])
            out.add(" ".join(words[:-1]))
            out.add(" ".join(words[1:]))
        # The phrase embedded in a longer sentence should still be a
        # positive, so it is deliberately NOT added here.

    return sorted(p for p in out if p.strip().lower() not in wake_norm)


def noise_clips(rng, n: int) -> list:
    """A minority share of silence / pink noise clips.

    Retained because the room genuinely is quiet sometimes, but capped , 
    these used to be the entire negative class.
    """
    clips = []
    for i in range(n):
        n_samples = int(rng.uniform(1.2, 3.0) * SAMPLE_RATE)
        kind = i % 3
        if kind == 0:
            pcm = np.zeros(n_samples, dtype=np.int16)
        elif kind == 1:
            pcm = rng.integers(-600, 600, n_samples, dtype=np.int16)
        else:
            w = rng.standard_normal(n_samples)
            p = np.cumsum(w)
            pcm = (p / (np.abs(p).max() + 1e-9) * 800).astype(np.int16)
        clips.append(pcm)
    return clips


def summarise(counts: dict) -> str:
    total = sum(counts.values()) or 1
    parts = [f"{k}={v} ({100 * v / total:.0f}%)" for k, v in counts.items()]
    return ", ".join(parts)
