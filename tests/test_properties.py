r"""Property-based tests (Hypothesis) for the detector and redaction pipeline.

Inputs are GENERATED: phone numbers in many spoken/numeral forms, emails, self-introductions,
harmless numeric phrases, random filler, random word timing and pauses, random splits into
final results, random result delays, frame sizes, and holdbacks. Each property must hold for
every generated case. Hypothesis shrinks any failure to a minimal counterexample.

Like the fixtures, this is SIMULATED STT: transcripts are generated, not recognized from
audio. These properties test the detector and pipeline logic under a wide distribution. They
do not measure real recognition accuracy, and pass rates here are not real-world leak rates.

All names, numbers, and addresses are fictional (555 numbers, example.com).

Run:  worker\.venv\Scripts\python.exe tests\test_properties.py
"""
import os
import sys
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from detector import Detector  # noqa: E402
from redaction import RedactionPipeline  # noqa: E402
from stt import STTResult, Word  # noqa: E402

SR = 1000                  # samples per second in the simulation
ORIG = 32000               # original sample value; telephone static is clamped to +/-30000
FRAME_ORIG = ORIG.to_bytes(2, "little", signed=True)

DIGIT_WORD = {"0": ["zero", "oh"], "1": ["one"], "2": ["two"], "3": ["three"], "4": ["four"],
              "5": ["five"], "6": ["six"], "7": ["seven"], "8": ["eight"], "9": ["nine", "niner"]}
FILLER = ["hello", "so", "anyway", "well", "you", "can", "reach", "me", "on", "it's", "the",
          "number", "please", "thanks", "okay", "ring", "anytime", "later", "tonight"]
NAMES = ["cedar", "maple", "birch", "willow", "juniper", "aspen", "rowan", "hazel"]
TLDS = ["com", "org", "net"]

SETTINGS = settings(max_examples=300, deadline=None,
                    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
RESULTS = []
STATS = {"cases": 0, "cases_with_recorded_leak": 0}


# ----------------------------------------------------------------------------- strategies
@st.composite
def phone_tokens(draw):
    """7-11 digits rendered as spoken words, digit strings, groups, or joined groups."""
    digits = draw(st.lists(st.sampled_from("0123456789"), min_size=7, max_size=11))
    groups, i = [], 0
    while i < len(digits):
        n = draw(st.integers(1, 4))
        groups.append(digits[i:i + n])
        i += n
    tokens, pending = [], []
    for g in groups:
        style = draw(st.sampled_from(["words", "numeral", "joined"]))
        if style == "words":
            tokens.extend(draw(st.sampled_from(DIGIT_WORD[d])) for d in g)
        elif style == "numeral":
            tokens.append("".join(g))
        else:
            pending.append("".join(g))
            if len(pending) >= 2 or draw(st.booleans()):
                tokens.append(draw(st.sampled_from(["-", "."])).join(pending))
                pending = []
    if pending:
        tokens.append("-".join(pending))
    return tokens


@st.composite
def email_tokens(draw):
    style = draw(st.sampled_from(["word", "word_digits", "spelled"]))
    name = draw(st.sampled_from(NAMES))
    if style == "word":
        local = [name]
    elif style == "word_digits":
        local = [name, str(draw(st.integers(1, 99)))]
    else:
        local = list(name)  # spelled out letter by letter
    return local + ["at", "example", "dot", draw(st.sampled_from(TLDS))]


@st.composite
def harmless_phrase(draw):
    """The spec's named false-positive examples: age, height, pet count, plus clock times."""
    kind = draw(st.sampled_from(["age", "height", "pets", "time"]))
    lead = draw(st.sampled_from([["i'm"], ["i", "am"], ["im"]]))
    if kind == "age":
        age = draw(st.sampled_from([["twenty", "eight"], ["thirty", "five"], ["nineteen"],
                                    ["forty"], ["twenty", "one"], ["sixty", "two"]]))
        tail = draw(st.sampled_from([[], ["years", "old"]]))
        return lead + age + tail
    if kind == "height":
        return lead + [draw(st.sampled_from(["five", "six"])), draw(st.sampled_from(["foot", "feet"])),
                       draw(st.sampled_from(["two", "ten", "eleven", "four"]))]
    if kind == "pets":
        count = draw(st.sampled_from([["two"], ["three"], ["one"], ["two", "or", "three"]]))
        return ["i", "have"] + count + [draw(st.sampled_from(["dogs", "cats", "dog"]))]
    return ["see", "you", "at", draw(st.sampled_from(["nine", "seven", "ten"])),
            *draw(st.sampled_from([[], ["thirty"], ["fifteen"]]))]


fillers = st.lists(st.sampled_from(FILLER), min_size=0, max_size=4)


@st.composite
def timed(draw, tokens, max_gap=0.6):
    """Assign word timings with random durations and pauses."""
    t = draw(st.floats(0.0, 0.3))
    words = []
    for tok in tokens:
        t += draw(st.floats(0.0, max_gap))
        dur = draw(st.floats(0.05, 0.4))
        words.append(Word(tok, round(t, 3), round(t + dur, 3)))
        t += dur
    return words


# ----------------------------------------------------------------------------- simulation
def simulate(words, splits, delays, holdback_ms, frame):
    """Stream frames in real time; deliver each final chunk after its delay; drain after
    every frame; finish with an end-of-speech flush. Returns (released, pipeline, total)."""
    total = int(round((words[-1].end + 0.3) * SR))
    total += (-total) % frame
    p = RedactionPipeline(SR, holdback_ms=holdback_ms, max_hold_ms=600000, pad_ms=0)
    cuts = sorted(set(splits))
    chunks, prev = [], 0
    for c in cuts + [len(words)]:
        if c > prev:
            chunks.append(words[prev:c])
            prev = c
    finals = []
    for i, ch in enumerate(chunks):
        end_s = ch[-1].end if i < len(chunks) - 1 else total / SR
        due = int(round((end_s + delays[i % len(delays)]) * SR))
        finals.append((due, STTResult(words=[Word(w.text, w.start, w.end, True) for w in ch],
                                      final=True, processed_end=end_s)))
    released, k, cursor = [], 0, 0
    while cursor < total:
        p.push_frame(FRAME_ORIG * frame)
        cursor += frame
        while k < len(finals) and finals[k][0] <= cursor:
            p.push_result(finals[k][1])
            k += 1
        released.extend(p.drain())
    for _, r in finals[k:]:
        p.push_result(r)
    p.push_result(STTResult(words=[], is_end_of_speech=True, eos_end_time=total / SR))
    released.extend(p.drain())
    return released, p, total


def unmasked_in(released, a, b):
    """Count released original (unmasked) samples inside [a, b)."""
    n = 0
    for start, pcm in released:
        end = start + len(pcm) // 2
        lo, hi = max(a, start), min(b, end)
        for i in range(lo, hi):
            off = (i - start) * 2
            if pcm[off:off + 2] == FRAME_ORIG:
                n += 1
    return n


def span_samples(words):
    return int(round(words[0].start * SR)), int(round(words[-1].end * SR))


# ----------------------------------------------------------------------------- properties
@SETTINGS
@given(st.data())
def p1_phone_recall(data):
    """Every generated phone number is flagged as a phone across all its tokens."""
    pre, num, post = data.draw(fillers), data.draw(phone_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + num + post))
    tw = words[len(pre):len(pre) + len(num)]
    spans = [s for s in Detector().detect(words) if s.kind == "phone" and not s.potential]
    assert any(s.start <= tw[0].start and s.end >= tw[-1].end for s in spans), (
        f"not flagged: {[w.text for w in words]}")


@SETTINGS
@given(st.data())
def p2_email_recall(data):
    """Every generated email (word, word+digits, or spelled local part) is fully flagged."""
    pre, em, post = data.draw(fillers), data.draw(email_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + em + post))
    tw = words[len(pre):len(pre) + len(em)]
    spans = [s for s in Detector().detect(words) if s.kind == "email"]
    assert any(s.start <= tw[0].start and s.end >= tw[-1].end for s in spans), (
        f"not fully flagged: {[w.text for w in words]} spans={[(s.start, s.end) for s in spans]}")


@SETTINGS
@given(st.data())
def p3_intro_recall(data):
    """'my name is <name>' always flags the name."""
    pre, post = data.draw(fillers), data.draw(fillers)
    name = data.draw(st.sampled_from(NAMES))
    words = data.draw(timed(pre + ["my", "name", "is", name] + post))
    nw = words[len(pre) + 3]
    assert any(s.kind == "intro" and s.start <= nw.start and s.end >= nw.end
               for s in Detector().detect(words)), f"not flagged: {[w.text for w in words]}"


@SETTINGS
@given(st.data())
def p4_harmless_not_flagged(data):
    """Ages, heights, pet counts, and times are never flagged (not even provisionally)."""
    pre, phrase, post = data.draw(fillers), data.draw(harmless_phrase()), data.draw(fillers)
    words = data.draw(timed(pre + phrase + post))
    spans = Detector().detect(words)
    assert not spans, f"false positive: {[w.text for w in words]} -> {[(s.kind, s.potential) for s in spans]}"


@SETTINGS
@given(st.data())
def p5_pipeline_accountability(data):
    """For any split, pause, delay, frame size, and holdback: any released identifier
    sample is masked, or the leak is recorded (leak:/miss:). Never silent."""
    pre, num, post = data.draw(fillers), data.draw(phone_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + num + post))
    splits = data.draw(st.lists(st.integers(1, max(1, len(words) - 1)), max_size=4))
    delays = data.draw(st.lists(st.floats(0.0, 0.6), min_size=1, max_size=5))
    holdback = data.draw(st.sampled_from([0, 100, 300, 800, 2500]))
    frame = data.draw(st.sampled_from([10, 20, 50]))
    released, p, _ = simulate(words, splits, delays, holdback, frame)
    a, b = span_samples(words[len(pre):len(pre) + len(num)])
    leaked = unmasked_in(released, a, b)
    recorded = [e for e in p.events if e.startswith(("leak:", "miss:"))]
    STATS["cases"] += 1
    by = STATS.setdefault("by_holdback", {}).setdefault(holdback, [0, 0])
    by[0] += 1
    if recorded:
        STATS["cases_with_recorded_leak"] += 1
        by[1] += 1
    assert leaked == 0 or recorded, (
        f"silent leak of {leaked} samples: words={[w.text for w in words]} splits={splits} "
        f"holdback={holdback}")


@SETTINGS
@given(st.data())
def p6_long_holdback_never_leaks(data):
    """With holdback longer than the whole utterance, no identifier sample is ever
    released unmasked and no leak is recorded."""
    pre, num, post = data.draw(fillers), data.draw(phone_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + num + post))
    splits = data.draw(st.lists(st.integers(1, max(1, len(words) - 1)), max_size=4))
    delays = data.draw(st.lists(st.floats(0.0, 0.6), min_size=1, max_size=5))
    holdback = int((words[-1].end + 2.0) * 1000)
    released, p, _ = simulate(words, splits, delays, holdback, 20)
    a, b = span_samples(words[len(pre):len(pre) + len(num)])
    assert unmasked_in(released, a, b) == 0 and not p.events, (
        f"leak despite long holdback: {[w.text for w in words]} events={p.events}")


@SETTINGS
@given(st.data())
def p7_harmless_audio_untouched(data):
    """Harmless speech passes through the pipeline unmasked."""
    pre, phrase, post = data.draw(fillers), data.draw(harmless_phrase()), data.draw(fillers)
    words = data.draw(timed(pre + phrase + post))
    splits = data.draw(st.lists(st.integers(1, max(1, len(words) - 1)), max_size=3))
    released, _, _ = simulate(words, splits, [0.2], 300, 20)
    masked = sum(len(pcm) // 2 for _, pcm in released) - unmasked_in(released, 0, 10**9)
    assert masked == 0, f"{masked} harmless samples masked: {[w.text for w in words]}"


@SETTINGS
@given(st.data())
def p8_release_order_and_flush(data):
    """Released frames are contiguous from 0, never duplicated, and after the final flush
    every frame up to the confirmed end has been released (no stuck audio)."""
    pre, num, post = data.draw(fillers), data.draw(phone_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + num + post))
    splits = data.draw(st.lists(st.integers(1, max(1, len(words) - 1)), max_size=4))
    delays = data.draw(st.lists(st.floats(0.0, 0.6), min_size=1, max_size=5))
    frame = data.draw(st.sampled_from([10, 20, 50]))
    released, _, total = simulate(words, splits, delays, data.draw(st.sampled_from([0, 300, 2500])), frame)
    pos = 0
    for start, pcm in released:
        assert start == pos, f"gap/duplicate at {start} (expected {pos})"
        pos += len(pcm) // 2
    assert pos == total, f"stuck audio: released {pos} of {total} samples"


PROPERTIES = [p1_phone_recall, p2_email_recall, p3_intro_recall, p4_harmless_not_flagged,
              p5_pipeline_accountability, p6_long_holdback_never_leaks,
              p7_harmless_audio_untouched, p8_release_order_and_flush]


def main() -> int:
    print("PROPERTY-BASED (Hypothesis) - simulated STT; not real recognition\n", flush=True)
    for prop in PROPERTIES:
        try:
            prop()
            RESULTS.append((prop.__name__, True))
            print(f"PASS {prop.__name__}: {prop.__doc__.strip().splitlines()[0]}", flush=True)
        except Exception as e:
            RESULTS.append((prop.__name__, False))
            msg = str(e).strip().splitlines()
            print(f"FAIL {prop.__name__}: {msg[0] if msg else type(e).__name__}", flush=True)
            if not isinstance(e, AssertionError):
                traceback.print_exc()
    if STATS["cases"]:
        print(f"\np5: {STATS['cases_with_recorded_leak']}/{STATS['cases']} generated cases recorded a "
              f"leak (all recorded, none silent if p5 passed). Generated mix, NOT a real-world rate.")
        for hb, (n, leaks) in sorted(STATS.get("by_holdback", {}).items()):
            print(f"    holdback {hb:>5} ms: {leaks}/{n} cases recorded a leak")
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n{passed}/{len(RESULTS)} properties passed (PROPERTY-BASED, simulated STT)")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
