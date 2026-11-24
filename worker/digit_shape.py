"""Content-free digit-pattern diagnostic (opt-in: DIGIT_SHAPE_LOG=1).

Purpose: find out how the live recognizer formats spoken numbers, without logging them.
Authorized by the author 2026-11-23 for live test 4: "log only group lengths, timing, and
event order - never actual digits, transcripts, or audio."

For one final result, shape() returns a string such as  "_ 3+4"  or  "_ 3 _ 4!":
  - each numeric token becomes the LENGTHS of its digit groups, joined by "+" when a token
    contains separators (e.g. a token like 555-0100 becomes "3+4"; the digits are dropped)
  - a spoken single-digit word ("five") becomes "1"
  - "!" marks a token that contains digits but that the detector does NOT count as digits
    (the suspected gap: such a number can never become a complete phone number)
  - "_" stands for one or more non-numeric words (no word text, no word count)
Timing is reported separately, rounded to 0.1 s. Nothing else is kept.
"""
from __future__ import annotations

import re

from detector import NUMBER_WORDS, _digit_count, _norm
from stt import Word

_GROUPS = re.compile(r"\d+")


def _token_shape(w: Word) -> str | None:
    s = _norm(w)
    if s in NUMBER_WORDS:
        return "1"
    groups = _GROUPS.findall(s)
    if not groups:
        return None
    lengths = "+".join(str(len(g)) for g in groups)
    return lengths if _digit_count(w) > 0 else lengths + "!"


def shape(words: list[Word]) -> str | None:
    """Shape of the numeric tokens in one final result, or None if it has none."""
    parts: list[str] = []
    found = False
    for w in words:
        t = _token_shape(w)
        if t is None:
            if not parts or parts[-1] != "_":
                parts.append("_")
        else:
            parts.append(t)
            found = True
    return " ".join(parts) if found else None


def numeric_span(words: list[Word]) -> tuple[float, float] | None:
    """(start, end) in stream seconds of the numeric tokens, rounded to 0.1 s."""
    nums = [w for w in words if _token_shape(w) is not None]
    if not nums:
        return None
    return round(nums[0].start, 1), round(nums[-1].end, 1)
