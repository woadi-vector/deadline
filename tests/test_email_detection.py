r"""Email RECOGNITION tests (detector only; SIMULATED transcripts, no audio, no network).

These check whether the detector flags the right span. They do NOT show that audio was
protected: a late recognition can't recover audio already released. That's tested separately
in tests/test_redaction.py (R25-R27). All addresses are fictional (example.com is reserved).

Run:  worker\.venv\Scripts\python.exe tests\test_email_detection.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from detector import Detector  # noqa: E402
from stt import Word  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


def words(tokens, gap_after=None, gap_s=0.0):
    """Tokens 0.3 s apart; optionally a pause of gap_s after index gap_after (a split utterance)."""
    out, t = [], 0.0
    for i, tok in enumerate(tokens):
        out.append(Word(tok, t, t + 0.3))
        t += 0.3
        if gap_after is not None and i == gap_after:
            t += gap_s
    return out


def email_spans(ws):
    return [s for s in Detector().detect(ws) if s.kind == "email"]


def covers(ws, first, last):
    """Exactly one email span, covering tokens first..last (inclusive) and nothing before."""
    sp = email_spans(ws)
    return len(sp) == 1 and abs(sp[0].start - ws[first].start) < 1e-9 and abs(sp[0].end - ws[last].end) < 1e-9


POSITIVE = {
    # name: (tokens, first identifying index, last identifying index, gap_after, gap_s)
    "E1 joined address in one token": (["it's", "cedar.test@example.com"], 1, 1, None, 0),
    "E2 joined, short local part": (["email", "test@example.com", "thanks"], 1, 1, None, 0),
    "E3 spoken local + spoken domain": (["my", "email", "is", "cedar", "dot", "test", "at", "example", "dot", "com"], 3, 9, None, 0),
    "E4 spoken local + joined domain": (["my", "email", "is", "cedar", "dot", "test", "at", "example.com"], 3, 7, None, 0),
    "E5 joined local + spoken domain": (["email", "is", "cedar.test", "at", "example", "dot", "com"], 2, 6, None, 0),
    "E6 local + @domain token": (["email", "is", "cedar", "@example.com"], 2, 3, None, 0),
    "E7 bare @ token": (["email", "is", "cedar", "@", "example.com"], 2, 4, None, 0),
    "E8 subdomain spoken": (["it's", "cedar", "at", "mail", "dot", "example", "dot", "org"], 1, 7, None, 0),
    "E9 split before 'at', 4 s pause, spoken domain": (["my", "email", "is", "cedar", "dot", "test", "at", "example", "dot", "com"], 3, 9, 5, 4.0),
    "E10 split before 'at', 4 s pause, joined domain": (["my", "email", "is", "cedar", "dot", "test", "at", "example.com"], 3, 7, 5, 4.0),
    "E11 split after 'at', 4 s pause": (["my", "email", "is", "cedar", "dot", "test", "at", "example", "dot", "com"], 3, 9, 6, 4.0),
    "E12 split, domain arrives as @token": (["my", "email", "is", "cedar", "dot", "test", "@example.com"], 3, 6, 5, 4.0),
}

HARMLESS = {
    "F1 ordinary 'at' (place)": ["i'm", "at", "home", "now"],
    "F2 ordinary 'at' (time)": ["let's", "talk", "at", "9.30"],
    "F3 'look at' + words": ["look", "at", "the", "dog"],
    "F4 dotted number": ["it", "costs", "2.50", "today"],
    "F5 version string": ["running", "version", "1.2.3"],
    "F6 'dot' in speech, no TLD": ["connect", "the", "dot", "to", "the", "line"],
    "F7 'at' + label dot non-TLD": ["meet", "at", "noon", "dot", "okay"],
    "F8 trailing ellipsis": ["well", "dot", "dot", "dot"],
    "F9 email cue, no address": ["my", "email", "is", "private"],
    "F10 'at' then number": ["see", "you", "at", "5"],
}

if __name__ == "__main__":
    print("Email RECOGNITION tests (detector only; simulated transcripts; not audio protection)\n")
    for name, (toks, a, b, gap_after, gap_s) in POSITIVE.items():
        ws = words(toks, gap_after, gap_s)
        sp = email_spans(ws)
        check(f"{name} [SIMULATED]: flagged from the first identifying token to the last", covers(ws, a, b),
              f"spans={[(round(s.start, 2), round(s.end, 2)) for s in sp]} want=({ws[a].start:.2f}, {ws[b].end:.2f})")
    for name, toks in HARMLESS.items():
        sp = email_spans(words(toks))
        check(f"{name} [SIMULATED]: not flagged as an email", not sp, f"spans={len(sp)}")
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed (SIMULATED, recognition only)")
    sys.exit(0 if all(RESULTS) else 1)
