r"""Offline probe: identifiers split across utterances (SIMULATED STT, no network).

Live test 4: the author heard an email's local part ("cedar dot test") before masking began
at "at". Hypothesis: Deepgram ended an utterance before "at", and end-of-speech released
that audio without waiting for the holdback.

Each case is a list of utterances (one final result each, optionally followed by
end-of-speech) with a pause before the next. Words starting with "*" identify someone.
Output: content-free events, plus how many identifying samples were released UNMASKED.
That figure comes from the pipeline's own record of released audio, so a silent escape
shows up even when no event is logged.

Run:  worker\.venv\Scripts\python.exe tests\probe_split_identifiers.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from detector import Detector  # noqa: E402
from redaction import RedactionPipeline  # noqa: E402
from stt import STTResult, Word  # noqa: E402

SR = 16000
FRAME = SR // 100
WORD = 0.3
HOLDBACK_MS = 2500


def run(utterances, pause_s=0.5, eos=True):
    p = RedactionPipeline(SR, holdback_ms=HOLDBACK_MS, max_hold_ms=20000, pad_ms=0,
                          detector=Detector(), auto_commit=False)
    t, ident, events = 0.0, [], []

    def advance_to(sec):
        while p.cursor < int(sec * SR):
            p.push_frame(b"\x10\x00" * FRAME)

    for k, utt in enumerate(utterances):
        ws = []
        for raw in utt:
            w = Word(raw.lstrip("*"), t, t + WORD)
            if raw.startswith("*"):
                ident.append((int(w.start * SR), int(w.end * SR)))
            ws.append(w)
            t += WORD
        advance_to(t)
        p.push_result(STTResult(ws, final=True, processed_end=t))
        if eos:
            p.push_result(STTResult([], is_end_of_speech=True, eos_end_time=t))
        p.drain()
        events += p.events
        p.events.clear()
        if k < len(utterances) - 1:   # pause: silent finals cover it
            end = t + pause_s
            while t < end - 1e-9:
                t = min(end, t + 0.1)
                advance_to(t)
                p.push_result(STTResult([], final=True, processed_end=t))
                p.drain()
                events += p.events
                p.events.clear()
    # trailing silence well past the holdback, then flush
    for _ in range(int(HOLDBACK_MS / 100) + 10):
        t += 0.1
        advance_to(t)
        p.push_result(STTResult([], final=True, processed_end=t))
        p.drain()
    events += p.events
    escaped = sum(p._unmasked_overlap(s, e) for s, e in ident)
    total = sum(e - s for s, e in ident)
    return events, escaped, total


CASES = {
    "email split before 'at'": [["my", "email", "is", "*cedar", "*dot", "*test"],
                                ["*at", "*example", "*dot", "*com"]],
    "email split after 'at'": [["my", "email", "is", "*cedar", "*dot", "*test", "*at"],
                               ["*example", "*dot", "*com"]],
    "name split after 'is'": [["my", "name", "is"], ["*juniper"]],
    "name in one utterance": [["my", "name", "is", "*juniper"], ["okay"]],
    "phone split mid-number": [["call", "*555"], ["*0142"]],
}

if __name__ == "__main__":
    for pause in (0.5, 1.5, 3.5):
        print(f"\n=== pause between utterances {pause:.1f} s (holdback {HOLDBACK_MS} ms) ===")
        for name, utts in CASES.items():
            ev, esc, tot = run(utts, pause_s=pause)
            print(f"{name:26s} escaped={esc:6d}/{tot:<6d} events={ev or ['nothing']}")
