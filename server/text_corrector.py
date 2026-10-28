"""
Post-Whisper transcription fixer.

Whisper on short college-receptionist queries makes a handful of
predictable mistakes:
  - "Help me out the sports facilities" instead of "Tell me about..."
  - "May I devi" / "may a devi" instead of "Maya Devi"
  - "may a / maya" prefixed names get split oddly
  - filler vs. command verbs ("hell me" → "tell me")

These are pure phrase-level substitutions — no fuzzy matching, so
the corrector never silently rewrites a query the user actually said.
Anything outside this map passes through unchanged.

Keep this list short and surgical. Broad fuzzy matches would corrupt
real user queries far more often than they'd help.
"""
from __future__ import annotations

import re

# Each tuple is (compiled_pattern, replacement). Patterns are
# case-insensitive and word-bounded so they don't match inside larger
# words. Ordering matters: more specific patterns first.
_RULES: list[tuple[re.Pattern[str], str]] = [
    # "Help me out the X" / "Help me out a X" → "Tell me about the/a X"
    (re.compile(r"\bhelp me out (?:the|a|an)\b", re.IGNORECASE), "Tell me about the"),
    # "Help me out about X" → "Tell me about X"
    (re.compile(r"\bhelp me out about\b", re.IGNORECASE), "Tell me about"),
    # "Hell me about X" → "Tell me about X"
    (re.compile(r"\bhell me about\b", re.IGNORECASE), "Tell me about"),
    # College-name mis-hearings.
    (re.compile(r"\bmay\s*i\s*devi\b", re.IGNORECASE), "Maya Devi"),
    (re.compile(r"\bmay\s*a\s*devi\b", re.IGNORECASE), "Maya Devi"),
    (re.compile(r"\bmayer\s*devi\b", re.IGNORECASE), "Maya Devi"),
    # Common department/facility re-spellings.
    (re.compile(r"\bb\s*tech\b", re.IGNORECASE), "B Tech"),
    (re.compile(r"\bm\s*tech\b", re.IGNORECASE), "M Tech"),
    (re.compile(r"\bb\s*c\s*a\b", re.IGNORECASE), "BCA"),
    (re.compile(r"\bm\s*b\s*a\b", re.IGNORECASE), "MBA"),
]


def correct(text: str) -> str:
    """Return `text` with known Whisper mis-hearings substituted."""
    if not text:
        return text
    out = text
    for pat, repl in _RULES:
        out = pat.sub(repl, out)
    # Collapse double spaces introduced by replacements.
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out
