"""Initial identifier detector: phone numbers, emails, explicit self-introductions.

Input: a list of committed STT words (with timestamps). Output: flagged spans in
seconds. The redaction pipeline maps these to sample ranges with padding and
replaces them with telephone-band static.

Scope is deliberately narrow and honest: this catches direct, spoken identifiers.
It does NOT claim to catch contextual names/employers, evasion, or cross-call clues,
and it does NOT guarantee zero leaks.

Property-based tests (tests/test_properties.py) drove three fixes: digit groups joined by
separators ("555-0100") now count; email local parts with digits or spelled letters are
covered from their first token; "I'm <number or common word>" (an age, height, mood) is
not treated as a self-introduction.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from stt import Word

NUMBER_WORDS = {
    "zero": 1, "oh": 1, "o": 1, "one": 1, "two": 1, "three": 1, "four": 1,
    "five": 1, "six": 1, "seven": 1, "eight": 1, "nine": 1, "niner": 1,
}
# Number words that are not single digits (ages, heights, counts). Never a name.
OTHER_NUMBER_WORDS = {
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
    "eighty", "ninety", "hundred",
}
# Common words that follow "I'm" / "call me" but are not names. A heuristic, not complete.
NOT_A_NAME = {
    "a", "an", "the", "not", "so", "really", "just", "from", "in", "at", "on", "here", "there",
    "going", "gonna", "good", "fine", "ok", "okay", "sure", "sorry", "glad", "happy", "tired",
    "back", "home", "free", "busy", "new", "single", "also", "still", "very", "pretty", "kind",
    "sort", "doing", "well", "great", "alright", "all", "about", "looking", "calling", "trying",
    "married", "divorced", "excited", "nervous", "into", "with", "like", "only", "always",
    "never", "usually", "actually", "later", "tomorrow", "tonight", "anytime", "sometime",
}
_SEPARATED_DIGITS = re.compile(r"^[\d\-.()]+$")
TLDS = {"com", "org", "net", "io", "edu", "gov", "co", "us", "me"}
# Spoken separators inside an email local part ("cedar dot test", "jo underscore lee").
_LOCAL_SEPARATORS = {"dot", "period", "underscore", "dash", "hyphen"}
# Words that end the backward scan: they introduce the address, they aren't part of it.
_NOT_LOCAL_PART = {"is", "email", "e-mail", "address", "my", "me", "at", "to", "it's", "its"}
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
    if _SEPARATED_DIGITS.match(s):  # "555-0100", "555.0100", "(555)"
        return sum(ch.isdigit() for ch in s)
    return 0


def _is_numberish(s: str) -> bool:
    return s in NUMBER_WORDS or s in OTHER_NUMBER_WORDS or any(ch.isdigit() for ch in s)


def _is_letter(s: str) -> bool:
    return len(s) == 1 and s.isalpha()


def _is_digitish(s: str) -> bool:
    return s.isdigit() or s in NUMBER_WORDS


class Detector:
    def __init__(self, min_digits: int = 7, potential_min: int = 3, mask_open_prefixes: bool = True):
        self.min_digits = min_digits
        # Runs of digit-words >= potential_min but < min_digits are "potential" prefixes:
        # they might become a phone number. The pipeline masks audio overlapping a
        # provisional prefix rather than releasing it unchanged.
        self.potential_min = potential_min
        # Experiment (2026-11-07): a digit run that ends at the newest committed word is
        # UNRESOLVED (the next result may extend it), so it is masked at any length until a
        # following non-digit word closes it. This costs false positives when a result
        # boundary falls right after an ordinary number. It does not protect against
        # arbitrary pauses or deliberate evasion (e.g. filler words between digits).
        self.mask_open_prefixes = mask_open_prefixes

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
                open_run = j == len(words)  # ends at the newest committed word: may still grow
                if total >= self.min_digits:
                    spans.append(FlaggedSpan(words[i].start, words[j - 1].end, "phone"))
                elif total >= self.potential_min or (self.mask_open_prefixes and open_run):
                    # potential prefix: mask on release, don't release unchanged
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
                        spans.append(FlaggedSpan(words[self._local_part_start(low, k)].start,
                                                 words[m + 1].end, "email"))
                        break
            # literal token containing "@"
            if "@" in low[k]:
                spans.append(FlaggedSpan(words[k].start, words[k].end, "email"))
        return spans

    @staticmethod
    def _local_part_start(low: list[str], k: int) -> int:
        """Index of the first token of an email local part ending just before "at" (index k).
        Covers spelled letters ("c e d a r"), a name followed by digits ("cedar 29"), and
        parts joined by spoken separators ("cedar dot test", "jo underscore lee").
        (Live test 4: only "test" of "cedar dot test" was covered; "cedar dot" was outside
        the span, so with early release removed it would have escaped silently.)"""
        j = k - 1
        while True:
            if _is_letter(low[j]) or _is_digitish(low[j]):
                while j - 1 >= 0 and (_is_letter(low[j - 1]) or _is_digitish(low[j - 1])):
                    j -= 1
                if all(_is_digitish(x) for x in low[j:k]) and j - 1 >= 0:
                    j -= 1  # include the name the digits belong to
            # extend over "<part> dot <part>" etc., one separator at a time
            if j - 2 >= 0 and low[j - 1] in _LOCAL_SEPARATORS and low[j - 2] not in _NOT_LOCAL_PART:
                j -= 2
                continue
            return j

    def _detect_intros(self, words: list[Word]) -> list[FlaggedSpan]:
        spans: list[FlaggedSpan] = []
        low = [_norm(w) for w in words]
        for i in range(len(words)):
            for pat in INTRO_PATTERNS:
                if i + len(pat) <= len(words) and low[i:i + len(pat)] == pat:
                    name_end = i + len(pat)
                    nxt = low[name_end] if name_end < len(words) else ""
                    if _is_numberish(nxt) or nxt in NOT_A_NAME:
                        break  # "I'm forty", "I'm five foot ten", "I'm tired": not a name
                    cnt = 0
                    stop = {"and", "but", "i", "you", "from", "at", "dot", "is", "im", "i'm"}
                    while name_end < len(words) and cnt < 2 and low[name_end] not in stop:
                        name_end += 1
                        cnt += 1
                    if name_end > i + len(pat):
                        spans.append(FlaggedSpan(words[i].start, words[name_end - 1].end, "intro"))
                    break
        return spans
