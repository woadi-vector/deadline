"""Content-free email-format diagnostic (opt-in: EMAIL_SHAPE_LOG=1).

Purpose: find out how the live recognizer formats spoken email addresses (live test 5: an
email after a 4 s pause produced no detection at all), without logging them.
Authorized by the author 2026-11-23: "format markers, timing and event order only. No token
text, addresses, transcripts or audio."

For one final result, shape() returns a string built ONLY from these markers:
  A   the word "at"                    D   the word "dot"
  @   a token containing "@" (alone, or with the markers below: "@.t")
  .   a token with an internal "."     t   ...whose last label is a known TLD (".t")
  T   a standalone known-TLD word      _   one or more other words (no text, no count)
Timing (first/last marker token, rounded to 0.1 s) is reported separately.
"""
from __future__ import annotations

from detector import TLDS, _norm
from stt import Word


def _token_marker(w: Word) -> str | None:
    s = _norm(w)
    if s == "at":
        return "A"
    if s == "dot":
        return "D"
    if s in TLDS:
        return "T"
    mark = ""
    if "@" in s:
        mark += "@"
    body = s.replace("@", "")
    if "." in body.strip("."):
        mark += "."
        if body.rsplit(".", 1)[-1] in TLDS:
            mark += "t"
    return mark or None


def shape(words: list[Word]) -> str | None:
    """Marker string for one final result, or None if it has no email-like marker."""
    parts: list[str] = []
    found = False
    for w in words:
        m = _token_marker(w)
        if m is None:
            if not parts or parts[-1] != "_":
                parts.append("_")
        else:
            parts.append(m)
            found = True
    return " ".join(parts) if found else None


def marker_span(words: list[Word]) -> tuple[float, float] | None:
    marked = [w for w in words if _token_marker(w) is not None]
    if not marked:
        return None
    return round(marked[0].start, 1), round(marked[-1].end, 1)
