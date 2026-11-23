r"""Offline probe: numbers that END a final result followed by end-of-speech (EOS).

Hypothesis from live test 3 (no transcript was logged, so this is a reconstruction):
Deepgram's 300 ms endpointing often closes an utterance right after a number. EOS releases
audio up to the confirmed end immediately, without the 2.5 s holdback, so the open-prefix
rule masks the number before the next words can show it was harmless.

Run:  worker\.venv\Scripts\python.exe tests\probe_split_release.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from detector import Detector  # noqa: E402
from redaction import RedactionPipeline  # noqa: E402
from stt import STTResult, Word  # noqa: E402

SR = 16000
FRAME = SR // 100


def run(parts, eos_after_each: bool, mask_open: bool):
    """parts: list of word lists (each one final result). Returns masked events + escapes."""
    p = RedactionPipeline(SR, holdback_ms=2500, max_hold_ms=8000, pad_ms=0,
                          detector=Detector(mask_open_prefixes=mask_open), auto_commit=False)
    t = 0.0
    events = []
    for words in parts:
        ws = []
        for w in words:
            ws.append(Word(w, t, t + 0.3))
            t += 0.3
        while p.cursor < int((t + 0.1) * SR):
            p.push_frame(b"\x10\x00" * FRAME)
        p.push_result(STTResult(ws, final=True, processed_end=t))
        if eos_after_each:
            p.push_result(STTResult([], is_end_of_speech=True, eos_end_time=t))
        p.drain()
        events += p.events
        p.events.clear()
    return events


CASES = {
    "H1 age, split after number": [["i'm", "28"], ["years", "old"]],
    "H2 pets, split after number": [["i", "have", "2"], ["dogs", "and", "3"], ["cats"]],
    "I1 phone, split mid-number": [["my", "number", "is", "555"], ["0100"]],
    "I1 phone, one final": [["my", "number", "is", "555", "0100"], ["okay"]],
}

for mask_open in (True, False):
    print(f"\n=== mask_open_prefixes={mask_open} ===")
    for eos in (True, False):
        for name, parts in CASES.items():
            ev = run(parts, eos, mask_open)
            print(f"{'EOS' if eos else 'no EOS'} | {name:30s} -> {ev or ['nothing']}")
