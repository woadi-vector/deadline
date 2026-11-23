r"""Offline probe: how the detector treats Deepgram-style numeral output (numerals=true).

No network. Inputs are hand-written guesses at Deepgram's formatting of the run-sheet lines;
the live run logged no transcript text, so these are hypotheses, not the actual words.
Each line is tried as one final result and split before its last word (endpointing can cut
a final right after a number).

Run:  worker\.venv\Scripts\python.exe tests\probe_numeral_forms.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from detector import Detector  # noqa: E402
from stt import Word  # noqa: E402

LINES = {
    "I1 phone": "my number is 555 0100",
    "I1 phone (joined)": "my number is 555-0100",
    "I1 phone (one token)": "my number is 5550100",
    "I5 phone": "555 0199",
    "I2 slow, first part": "call me at 555",
    "H1 age": "i'm 28 years old",
    "H2 pets": "i have 2 dogs and 3 cats",
    "H3 time": "let's talk at 9:30",
    "H4 money": "it was about $45",
    "H4 money (words)": "it was about 45 dollars",
    "H5 favorite": "my favorite number is 7",
}


def words(text, t0=0.0):
    out, t = [], t0
    for tok in text.split():
        out.append(Word(tok, t, t + 0.3))
        t += 0.3
    return out


def describe(spans):
    if not spans:
        return "nothing"
    return ", ".join(f"{s.kind}{'(provisional)' if getattr(s, 'potential', False) else ''}" for s in spans)


for mode in (True, False):
    print(f"\n=== mask_open_prefixes={mode} ===")
    for name, text in LINES.items():
        d = Detector(mask_open_prefixes=mode)
        whole = describe(d.detect(words(text)))
        print(f"{name:24s} one final: {whole}")
