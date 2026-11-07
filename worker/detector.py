"""Initial identifier detector: phone numbers, emails, explicit self-introductions.

Input: a list of committed STT words (with timestamps). Output: flagged spans in
seconds. The redaction pipeline maps these to sample ranges with padding and
replaces them with telephone-band static.

Scope is deliberately narrow and honest: this catches direct, spoken identifiers.
It does NOT claim to catch contextual names/employers, evasion, or cross-call clues,
and it does NOT guarantee zero leaks. False positives (age, height, counts) are a
later test concern.
"""
from __future__ import annotations

from dataclasses import dataclass

from stt import Word

NUMBER_WORDS = {
    "zero": 1, "oh": 1, "o": 1, "one": 1, "two": 1, "three": 1, "four": 1,
    "five": 1, "six": 1, "seven": 1, "eight": 1, "nine": 1, "niner": 1,
}
TLDS = {"com", "org", "net", "io", "edu", "gov", "co", "us", "me"}
INTRO_PATTERNS = [
    ["my", "name", "is"],
    ["my", "name's"],
    ["my", "names"],
    ["i'm"],
    ["im"],
    ["call", "me"],
    ["this", "is", "name"],  # weak; kept minimal
]


@dataclass
class FlaggedSpan:
    start: float  # seconds
    end: float
    kind: str
    potential: bool = False  # True = incomplete prefix (potential identifier, mask on release)


def _norm(w: Word) -> str:
    return w.text.lower().strip(".,;:!?()[]\"'-")


def _digit_count(w: Word) -> int:
    s = _norm(w)
    if s in NUMBER_WORDS:
        return 1
    if s.isdigit():
        return len(s)
    return 0


class Detector:
    def __init__(self, min_digits: int = 7, potential_min: int = 3):
        self.min_digits = min_digits
        # Item 4: runs of digit-words >= potential_min but < min_digits are "potential"
        # prefixes — they might become a phone number. The pipeline masks audio
        # overlapping a provisional prefix rather than releasing it unchanged.
        self.potential_min = potential_min

    def detect(self, words: list[Word]) -> list[FlaggedSpan]:
        spans: list[FlaggedSpan] = []
        spans += self._detect_numbers(words)
        spans += self._detect_emails(words)
        spans += self._detect_intros(words)
        return spans

    def _detect_numbers(self, words: list[Word]) -> list[FlaggedSpan]:
        spans: list[FlaggedSpan] = []
        i = 0
        while i < len(words):
            if _digit_count(words[i]) > 0:
                j = i
                total = 0
                while j < len(words) and _digit_count(words[j]) > 0:
                    total += _digit_count(words[j])
                    j += 1
                if total >= self.min_digits:
                    spans.append(FlaggedSpan(words[i].start, words[j - 1].end, "phone"))
                elif total >= self.potential_min:
                    # Item 4: potential prefix — mask on release, don't release unchanged
                    spans.append(FlaggedSpan(words[i].start, words[j - 1].end, "phone", potential=True))
                i = j
            else:
                i += 1
        return spans

    def _detect_emails(self, words: list[Word]) -> list[FlaggedSpan]:
        spans: list[FlaggedSpan] = []
        low = [_norm(w) for w in words]
        for k in range(len(words)):
            # spoken "name at host dot tld"
            if low[k] == "at" and 0 < k and k + 3 < len(words):
                for m in range(k + 1, min(len(words) - 1, k + 5) + 1):
                    if m < len(words) and low[m] == "dot" and m + 1 < len(words) and low[m + 1] in TLDS:
                        spans.append(FlaggedSpan(words[k - 1].start, words[m + 1].end, "email"))
                        break
            # literal token containing "@"
            if "@" in low[k]:
                spans.append(FlaggedSpan(words[k].start, words[k].end, "email"))
        return spans

    def _detect_intros(self, words: list[Word]) -> list[FlaggedSpan]:
        spans: list[FlaggedSpan] = []
        low = [_norm(w) for w in words]
        for i in range(len(words)):
            for pat in INTRO_PATTERNS:
                if i + len(pat) <= len(words) and low[i:i + len(pat)] == pat:
                    name_end = i + len(pat)
                    cnt = 0
                    stop = {"and", "but", "i", "you", "from", "at", "dot", "is", "im", "i'm"}
                    while name_end < len(words) and cnt < 2 and low[name_end] not in stop:
                        name_end += 1
                        cnt += 1
                    if name_end > i + len(pat):
                        spans.append(FlaggedSpan(words[i].start, words[name_end - 1].end, "intro"))
                    break
        return spans
