r"""Property-based tests (Hypothesis) for the detector and redaction pipeline.

Inputs are GENERATED: phone numbers in many spoken/numeral forms, emails, self-introductions,
ordinary numeric phrases, random filler, random word timing and pauses, random splits into
final results, random result delays, frame sizes, and holdbacks. Hypothesis shrinks any failure
to a minimal counterexample.

Results are reported in separate groups so a passing instrumentation test is never mistaken
for protection:
  MASKING         fails if any identifying audio sample escapes unmasked.
  LEAK REPORTING  instrumentation: passes only if every escape is recorded AND every recorded
                  leak is a real escape. Passing here does NOT mean audio was protected.
  FALSE POSITIVES ordinary numbers must not be masked.
  INTEGRITY       release order and final flush.

Modes (detector configuration):
  --mode=open    (default) unresolved digit prefixes are masked before release (experiment)
  --mode=closed  previous behavior: only closed runs of 3-6 digits are masked provisionally

SIMULATED STT: transcripts are generated, not recognized from audio. These properties test
the logic under a wide, edge-biased distribution. They do not measure real recognition
accuracy, and they do not show protection against arbitrary pauses or deliberate evasion.
All names, numbers, and addresses are fictional (555 numbers, example.com).

Run:  worker\.venv\Scripts\python.exe tests\test_properties.py [--mode=open|closed]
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

MODE = "open"
for _arg in sys.argv[1:]:
    if _arg.startswith("--mode="):
        MODE = _arg.split("=", 1)[1]
assert MODE in ("open", "closed"), f"unknown mode {MODE}"


def make_detector() -> Detector:
    return Detector(mask_open_prefixes=(MODE == "open"))


SR = 1000                  # samples per second in the simulation
ORIG = 32000               # original sample value; telephone static is clamped to +/-30000
FRAME_ORIG = ORIG.to_bytes(2, "little", signed=True)

DIGIT_WORD = {"0": ["zero", "oh"], "1": ["one"], "2": ["two"], "3": ["three"], "4": ["four"],
              "5": ["five"], "6": ["six"], "7": ["seven"], "8": ["eight"], "9": ["nine", "niner"]}
FILLER = ["hello", "so", "anyway", "well", "you", "can", "reach", "me", "on", "it's", "the",
          "number", "please", "thanks", "okay", "ring", "anytime", "later", "tonight"]
NAMES = ["cedar", "maple", "birch", "willow", "juniper", "aspen", "rowan", "hazel"]
TLDS = ["com", "org", "net"]
HOLDBACKS = [0, 100, 300, 800, 2500]

SETTINGS = settings(max_examples=300, deadline=None,
                    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])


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
    """Ordinary numbers: the spec's age/height/pet-count examples plus times and counts."""
    kind = draw(st.sampled_from(["age", "height", "pets", "time", "count"]))
    lead = draw(st.sampled_from([["i'm"], ["i", "am"], ["im"]]))
    if kind == "age":
        age = draw(st.sampled_from([["twenty", "eight"], ["thirty", "five"], ["nineteen"],
                                    ["forty"], ["twenty", "one"], ["sixty", "two"]]))
        return lead + age + draw(st.sampled_from([[], ["years", "old"]]))
    if kind == "height":
        return lead + [draw(st.sampled_from(["five", "six"])), draw(st.sampled_from(["foot", "feet"])),
                       draw(st.sampled_from(["two", "ten", "eleven", "four"]))]
    if kind == "pets":
        count = draw(st.sampled_from([["two"], ["three"], ["one"], ["two", "or", "three"]]))
        return ["i", "have"] + count + [draw(st.sampled_from(["dogs", "cats", "dog"]))]
    if kind == "count":
        return draw(st.sampled_from([["one", "more", "thing"], ["back", "in", "five", "minutes"],
                                     ["two", "of", "us"], ["room", "four", "please"]]))
    return ["see", "you", "at", draw(st.sampled_from(["nine", "seven", "ten"])),
            *draw(st.sampled_from([[], ["thirty"], ["fifteen"]]))]


fillers = st.lists(st.sampled_from(FILLER), min_size=0, max_size=4)
nonempty_fillers = st.lists(st.sampled_from(FILLER), min_size=1, max_size=4)


@st.composite
def timed(draw, tokens, max_gap=1.2):
    """Assign word timings with random durations and pauses (up to 1.2 s, so long, slow
    utterances over the pipeline's 8 s context window are generated too)."""
    t = draw(st.floats(0.0, 0.3))
    words = []
    for tok in tokens:
        t += draw(st.floats(0.0, max_gap))
        dur = draw(st.floats(0.05, 0.4))
        words.append(Word(tok, round(t, 3), round(t + dur, 3)))
        t += dur
    return words


@st.composite
def streamed_phone(draw, holdback=None):
    pre, num, post = draw(fillers), draw(phone_tokens()), draw(fillers)
    words = draw(timed(pre + num + post))
    splits = draw(st.lists(st.integers(1, max(1, len(words) - 1)), max_size=4))
    delays = draw(st.lists(st.floats(0.0, 0.6), min_size=1, max_size=5))
    hb = holdback if holdback is not None else draw(st.sampled_from(HOLDBACKS))
    frame = draw(st.sampled_from([10, 20, 50]))
    return words, (len(pre), len(pre) + len(num)), splits, delays, hb, frame


# ----------------------------------------------------------------------------- simulation
def simulate(words, splits, delays, holdback_ms, frame):
    """Stream frames in real time; deliver each final chunk after its delay; drain after
    every frame; finish with end-of-speech, then trailing silence past the holdback.
    Returns (released speech frames, pipeline, total speech samples)."""
    total = int(round((words[-1].end + 0.3) * SR))
    total += (-total) % frame
    p = RedactionPipeline(SR, holdback_ms=holdback_ms, max_hold_ms=600000, pad_ms=0,
                          detector=make_detector())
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
    # Trailing silence past the holdback, as in a real call: end of speech no longer releases
    # early (2026-11-23), so the last words release once silent finals pass the holdback.
    # The silence is not counted in `total`; only the speech must come out.
    tail_end = total + int(round(holdback_ms * SR / 1000)) + frame
    while cursor < tail_end:
        p.push_frame(FRAME_ORIG * frame)
        cursor += frame
        p.push_result(STTResult(words=[], final=True, processed_end=cursor / SR))
        released.extend(p.drain())
    return [(s, pcm) for s, pcm in released if s < total], p, total


def unmasked_in(released, a, b):
    """Count released original (unmasked) samples inside [a, b)."""
    n = 0
    for start, pcm in released:
        end = start + len(pcm) // 2
        for i in range(max(a, start), min(b, end)):
            off = (i - start) * 2
            if pcm[off:off + 2] == FRAME_ORIG:
                n += 1
    return n


def masked_in(released, a, b):
    total = 0
    for start, pcm in released:
        end = start + len(pcm) // 2
        total += max(0, min(b, end) - max(a, start))
    return total - unmasked_in(released, a, b)


def span_samples(words):
    return int(round(words[0].start * SR)), int(round(words[-1].end * SR))


def leak_events(p):
    return [e for e in p.events if e.startswith(("leak:", "miss:"))]


# ----------------------------------------------------------------------------- MASKING
@SETTINGS
@given(st.data())
def m1_phone_detected(data):
    """Every generated phone number is flagged as a phone across all its tokens."""
    pre, num, post = data.draw(fillers), data.draw(phone_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + num + post))
    tw = words[len(pre):len(pre) + len(num)]
    spans = [s for s in make_detector().detect(words) if s.kind == "phone" and not s.potential]
    assert any(s.start <= tw[0].start and s.end >= tw[-1].end for s in spans), (
        f"not flagged: {[w.text for w in words]}")


@SETTINGS
@given(st.data())
def m2_email_detected(data):
    """Every generated email (word, word+digits, or spelled local part) is fully flagged."""
    pre, em, post = data.draw(fillers), data.draw(email_tokens()), data.draw(fillers)
    words = data.draw(timed(pre + em + post))
    tw = words[len(pre):len(pre) + len(em)]
    spans = [s for s in make_detector().detect(words) if s.kind == "email"]
    assert any(s.start <= tw[0].start and s.end >= tw[-1].end for s in spans), (
        f"not fully flagged: {[w.text for w in words]}")


@SETTINGS
@given(st.data())
def m3_intro_detected(data):
    """'my name is <name>' always flags the name."""
    pre, post = data.draw(fillers), data.draw(fillers)
    name = data.draw(st.sampled_from(NAMES))
    words = data.draw(timed(pre + ["my", "name", "is", name] + post))
    nw = words[len(pre) + 3]
    assert any(s.kind == "intro" and s.start <= nw.start and s.end >= nw.end
               for s in make_detector().detect(words)), f"not flagged: {[w.text for w in words]}"


def _no_escape_at(holdback):
    @SETTINGS
    @given(streamed_phone(holdback=holdback))
    def prop(case):
        words, (i, j), splits, delays, hb, frame = case
        released, _, _ = simulate(words, splits, delays, hb, frame)
        a, b = span_samples(words[i:j])
        escaped = unmasked_in(released, a, b)
        assert escaped == 0, (f"{escaped} phone samples escaped: words={[w.text for w in words]} "
                              f"splits={splits} delays={[round(d, 2) for d in delays]} holdback={hb}")
    prop.__name__ = f"m4_phone_never_escapes_holdback_{holdback}ms"
    prop.__doc__ = (f"Streamed with any split, pause, delay, and frame size at a {holdback} ms "
                    f"holdback, no phone sample is released unmasked.")
    return prop


@SETTINGS
@given(st.data())
def m5_long_holdback_never_escapes(data):
    """With holdback longer than the whole utterance, no phone sample escapes and nothing is reported."""
    words, (i, j), splits, delays, _, _ = data.draw(streamed_phone(holdback=0))
    hb = int((words[-1].end + 2.0) * 1000)
    released, p, _ = simulate(words, splits, delays, hb, 20)
    a, b = span_samples(words[i:j])
    assert unmasked_in(released, a, b) == 0 and not leak_events(p), (
        f"escape despite long holdback: {[w.text for w in words]} events={p.events}")


# ----------------------------------------------------------------------------- LEAK REPORTING
@SETTINGS
@given(streamed_phone())
def l1_escape_is_recorded(case):
    """Any phone sample released unmasked produces a leak:/miss: event (never a silent escape)."""
    words, (i, j), splits, delays, hb, frame = case
    released, p, _ = simulate(words, splits, delays, hb, frame)
    a, b = span_samples(words[i:j])
    escaped = unmasked_in(released, a, b)
    assert escaped == 0 or leak_events(p), (
        f"silent escape of {escaped} samples: words={[w.text for w in words]} splits={splits} holdback={hb}")


@SETTINGS
@given(streamed_phone())
def l2_reports_only_real_escapes(case):
    """A leak:/miss: event is recorded only when identifying audio actually escaped unmasked."""
    words, (i, j), splits, delays, hb, frame = case
    released, p, _ = simulate(words, splits, delays, hb, frame)
    a, b = span_samples(words[i:j])
    escaped = unmasked_in(released, a, b)
    assert not leak_events(p) or escaped > 0, (
        f"false leak report {leak_events(p)} with 0 escaped: words={[w.text for w in words]} "
        f"splits={splits} holdback={hb}")


# ----------------------------------------------------------------------------- FALSE POSITIVES
@SETTINGS
@given(st.data())
def f1_ordinary_numbers_not_flagged(data):
    """Complete ordinary-number phrases followed by more speech are never flagged (not even provisionally)."""
    pre, phrase, post = data.draw(fillers), data.draw(harmless_phrase()), data.draw(nonempty_fillers)
    words = data.draw(timed(pre + phrase + post))
    spans = make_detector().detect(words)
    assert not spans, f"false positive: {[w.text for w in words]} -> {[(s.kind, s.potential) for s in spans]}"


@SETTINGS
@given(st.data())
def f2_ordinary_numbers_audio_untouched(data):
    """Ordinary-number speech in one final result, followed by more speech, passes through unmasked."""
    pre, phrase, post = data.draw(fillers), data.draw(harmless_phrase()), data.draw(nonempty_fillers)
    words = data.draw(timed(pre + phrase + post))
    released, _, total = simulate(words, [], [0.2], 300, 20)
    masked = masked_in(released, 0, total)
    assert masked == 0, f"{masked} ordinary samples masked: {[w.text for w in words]}"


# ----------------------------------------------------------------------------- INTEGRITY
@SETTINGS
@given(streamed_phone())
def i1_release_order_and_flush(case):
    """Released frames are contiguous from 0, never duplicated, and nothing is stuck after the final flush."""
    words, _, splits, delays, hb, frame = case
    released, _, total = simulate(words, splits, delays, hb, frame)
    pos = 0
    for start, pcm in released:
        assert start == pos, f"gap/duplicate at {start} (expected {pos})"
        pos += len(pcm) // 2
    assert pos == total, f"stuck audio: released {pos} of {total} samples"


GROUPS = [
    ("MASKING (fails if identifying audio escapes)",
     [m1_phone_detected, m2_email_detected, m3_intro_detected]
     + [_no_escape_at(h) for h in HOLDBACKS] + [m5_long_holdback_never_escapes]),
    ("LEAK REPORTING (instrumentation; passing does NOT mean audio was protected)",
     [l1_escape_is_recorded, l2_reports_only_real_escapes]),
    ("FALSE POSITIVES (ordinary numbers)",
     [f1_ordinary_numbers_not_flagged, f2_ordinary_numbers_audio_untouched]),
    ("INTEGRITY", [i1_release_order_and_flush]),
]


def main() -> int:
    print(f"PROPERTY-BASED (Hypothesis) - mode={MODE} - simulated STT; not real recognition\n", flush=True)
    failures = {}
    for title, props in GROUPS:
        print(f"== {title}", flush=True)
        for prop in props:
            try:
                prop()
                print(f"PASS {prop.__name__}", flush=True)
            except Exception as e:
                msg = str(e).strip().splitlines()
                first = msg[0] if msg else type(e).__name__
                print(f"FAIL {prop.__name__}: {first}", flush=True)
                failures.setdefault(title.split(" ")[0], []).append(prop.__name__)
                if not isinstance(e, AssertionError):
                    traceback.print_exc()
        print(flush=True)
    total = sum(len(p) for _, p in GROUPS)
    nfail = sum(len(v) for v in failures.values())
    print("summary:")
    for title, props in GROUPS:
        key = title.split(" ")[0]
        bad = failures.get(key, [])
        print(f"  {key + ':':16} {len(props) - len(bad)}/{len(props)} passed"
              + (f"  KNOWN FAILURES: {', '.join(bad)}" if bad else ""))
    print(f"\n{total - nfail}/{total} properties passed (PROPERTY-BASED, mode={MODE}, simulated STT)")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
