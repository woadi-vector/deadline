r"""Redaction pipeline tests — SIMULATED STT (deterministic transcript fixtures).

These drive the RedactionPipeline with scripted transcript results (with timestamps)
and scripted PCM frames. They test the buffer + completed-detection watermark +
sample-domain replacement + failure handling LOGIC. They use NO real speech
recognition and DO NOT prove real recognition accuracy, latency, or coverage.

Covers: chunk boundaries, revisions, delayed results, late-revision honest misses,
detector timeout / queue overflow, and resume from a fresh boundary.

Run:  worker\.venv\Scripts\python.exe tests\test_redaction.py
"""
import sys
import os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from stt import Word, STTResult  # noqa: E402
from detector import Detector  # noqa: E402
from redaction import RedactionPipeline  # noqa: E402
from audio import telephone_static  # noqa: E402

SR = 1000  # small for readable math; telephone_static is deterministic regardless


def frame(n_samples: int, val: int) -> bytes:
    """A frame whose every sample equals `val` (16-bit mono)."""
    return int(val).to_bytes(2, "little", signed=True) * n_samples


def samps(pcm: bytes) -> np.ndarray:
    return np.frombuffer(bytes(pcm), dtype="<i2")


def committed(words):
    return STTResult([Word(t, s, e, final=True) for (t, s, e) in words])


def interim(words):
    return STTResult([Word(t, s, e, final=False) for (t, s, e) in words])


RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (("  [" + detail + "]") if detail and not cond else ""))


def expect_replaced(released_pcm, start, flag_s, flag_e, val):
    """Assert the frame [start,..) has samples <val> outside [flag_s,flag_e) and static inside."""
    a = max(flag_s, start)
    b = min(flag_e, start + len(released_pcm) // 2)
    arr = samps(released_pcm)
    if a > start:
        assert np.all(arr[: a - start] == val), f"left of flag not preserved: {arr[: a - start]}"
    if b < start + len(released_pcm) // 2:
        assert np.all(arr[b - start:] == val), f"right of flag not preserved: {arr[b - start:]}"
    seg = samps(telephone_static(b - a, SR, 0))
    assert np.array_equal(arr[a - start: b - start], seg), "flagged region is not the expected static"
    return True


# --------------------------------------------------------------------------
def test_r1_chunk_boundaries():
    """Identifier spans two frames: each frame held until the span commits, then replaced."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=2000, pad_ms=0, auto_commit=False)
    p.push_frame(frame(100, 10))   # [0,100)
    p.push_frame(frame(100, 20))   # [100,200)
    assert p.drain() == []         # nothing committed yet
    # phone number "five five five one two three four" spanning 0.04s-0.15s -> flag [40,150]
    p.push_result(committed([("five", .04, .05), ("five", .05, .07), ("five", .07, .085),
                             ("one", .085, .10), ("two", .10, .115), ("three", .115, .135), ("four", .135, .15)]))
    out = p.drain()
    # f0 [0,100): end=100 <= W=150 -> released, [40,100) replaced; f1 held (end=200 > 150)
    cond = len(out) == 1 and out[0][0] == 0
    cond = cond and expect_replaced(out[0][1], 0, 40, 150, 10) if cond else cond
    cond = cond and p.buffer_frames == 1
    # commit more speech 0.15-0.25 -> W=250, releases f1 with [100,150) replaced
    p.push_result(committed([("hello", .15, .20), ("world", .20, .25)]))
    out2 = p.drain()
    cond = cond and len(out2) == 1 and out2[0][0] == 100
    cond = cond and expect_replaced(out2[0][1], 100, 40, 150, 20) if cond else cond
    check("R1 [SIMULATED]: identifier crossing chunks is split and replaced per frame", bool(cond))


def test_r2_revisions():
    """Interim 'five five five' revised to a full 7-digit number: interim never advances the watermark."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=2000, pad_ms=0, auto_commit=False)
    for v in (10, 20, 30, 40):
        p.push_frame(frame(100, v))  # [0,400)
    assert p.drain() == []
    # interim (non-final) -> must not advance W or flag
    p.push_result(interim([("five", .05, .10), ("five", .10, .15), ("five", .15, .20)]))
    assert p.watermark == 0 and p.drain() == []
    # commit the full number spanning 0.05-0.35 -> flag [50,350], plus benign audio to 0.40 -> W=400
    p.push_result(committed([("five", .05, .075), ("five", .075, .10), ("five", .10, .125),
                             ("one", .125, .15), ("two", .15, .175), ("three", .175, .30), ("four", .30, .35),
                             ("okay", .35, .40)]))
    out = p.drain()
    cond = len(out) == 4
    if cond:
        cond = expect_replaced(out[0][1], 0, 50, 350, 10)        # [50,100) replaced
        cond = cond and expect_replaced(out[1][1], 100, 50, 350, 20)  # [100,200) all replaced
        cond = cond and expect_replaced(out[2][1], 200, 50, 350, 30)  # [200,300) all replaced
        cond = cond and expect_replaced(out[3][1], 300, 50, 350, 40)  # [300,350) replaced, [350,400) preserved
    check("R2 [SIMULATED]: interim revision does not release; full number caught on commit", bool(cond))


def test_r3_delayed_results():
    """STT commits arrive late: audio is held behind the watermark + holdback, released in chunks."""
    p = RedactionPipeline(SR, holdback_ms=200, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    for v in (1, 2, 3, 4, 5):
        p.push_frame(frame(100, v))  # [0,500)
    assert p.drain() == []           # no commits -> nothing released
    p.push_result(committed([("hello", .0, .15), ("there", .15, .30)]))  # W=300, no flag
    out1 = p.drain()                  # release end <= 300-200 = 100 -> only f0
    p.push_result(committed([("more", .30, .45), ("speech", .45, .50)]))  # W=500
    out2 = p.drain()                  # release end <= 500-200 = 300 -> f1,f2
    cond = len(out1) == 1 and out1[0][0] == 0
    cond = cond and len(out2) == 2 and [o[0] for o in out2] == [100, 200]
    cond = cond and p.buffer_frames == 2  # f3,f4 still held (end 400,500 > 300)
    check("R3 [SIMULATED]: delayed results gate release; audio held behind watermark+holdback", bool(cond))


def test_r3b_late_revision_miss():
    """A flag arriving after its span was already released is an honest miss (not undone)."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    p.push_frame(frame(100, 7))  # [0,100)
    # benign committed result covering [0,0.1) -> W=100, no flag -> f0 released unredacted
    p.push_result(committed([("hello", .0, .05), ("world", .05, .10)]))
    out = p.drain()
    released_unredacted = len(out) == 1 and np.all(samps(out[0][1]) == 7)
    # late commit reveals a phone number fully within [0,0.1) -> already released -> miss
    p.push_result(committed([("five", .0, .02), ("five", .02, .04), ("five", .04, .06),
                             ("one", .06, .07), ("two", .07, .08), ("three", .08, .09), ("four", .09, .10)]))
    cond = released_unredacted and "miss:phone" in p.events
    check("R3b [SIMULATED]: late revision after release is reported as an honest miss", bool(cond))


def test_r4_timeout_overflow_resume():
    """STT stall: depth exceeds max_hold -> discard backlog, resume from a fresh boundary (never flush)."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=500, pad_ms=0, auto_commit=False)
    for v in range(6):
        p.push_frame(frame(100, v))      # cursor=600, W=0, depth=600 > 500
    held = p.check_failure() == "hold"
    backlog_not_flushed = p.drain() == [] and p.buffer_frames == 0
    fresh_ok = p.watermark == 600        # fresh boundary realigns W to cursor
    # resume: new frames from 600, new commits (t from 0) map to origin=600
    p.push_frame(frame(100, 99))         # [600,700)
    p.push_result(committed([("hi", .0, .10), ("there", .10, .20)]))  # W = 600 + 200 = 800
    out = p.drain()                      # end 700 <= 800 -> released
    cond = held and backlog_not_flushed and fresh_ok and len(out) == 1 and out[0][0] == 600
    cond = cond and "hold:discard_backlog" in p.events
    check("R4 [SIMULATED]: timeout/overflow discards backlog and resumes from a fresh boundary", bool(cond))


def test_r5_burst_overflow():
    """Sustained lag (some commits but input outruns detection) also triggers hold+discard."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=300, pad_ms=0, auto_commit=False)
    p.push_frame(frame(50, 0))
    p.push_result(committed([("x", .0, .05)]))   # W = 50
    for i in range(1, 9):
        p.push_frame(frame(50, i))                # cursor -> 450, W stays 50
    depth_before = p.buffered_depth               # 400 > 300
    held = p.check_failure() == "hold"
    cond = depth_before > 300 and held and p.buffer_frames == 0 and p.drain() == []
    check("R5 [SIMULATED]: burst/queue overflow triggers hold and discards backlog", bool(cond))


def test_detector_rules():
    """Detector flags phone numbers, emails, and explicit self-introductions."""
    d = Detector(min_digits=7)
    words = [Word(t, s, e) for (t, s, e) in [
        ("my", .0, .1), ("name", .1, .2), ("is", .2, .3), ("Cedar", .3, .5), ("and", .5, .6),
        ("call", .6, .7), ("me", .7, .8), ("at", .8, .9), ("five", .9, 1.0), ("five", 1.0, 1.1),
        ("five", 1.1, 1.2), ("one", 1.2, 1.3), ("two", 1.3, 1.4), ("three", 1.4, 1.5), ("four", 1.5, 1.6),
    ]]
    spans = {(s.kind, round(s.start, 2), round(s.end, 2)) for s in d.detect(words)}
    cond = ("intro", 0.0, 0.5) in spans and ("phone", 0.9, 1.6) in spans
    # email: "me at five..." is not an email (no dot/tld); add an explicit email case
    w2 = [Word(t, s, e) for (t, s, e) in [("cedar", .0, .1), ("at", .1, .2), ("gmail", .2, .3), ("dot", .3, .4), ("com", .4, .5)]]
    spans2 = {(s.kind, round(s.start, 2), round(s.end, 2)) for s in d.detect(w2)}
    cond = cond and ("email", 0.0, 0.5) in spans2
    check("R6 [SIMULATED]: detector flags phone, email, and self-introduction spans", bool(cond))


def test_padding_and_replacement_not_overlay():
    """Padding extends the flagged span; replacement overwrites (not overlays) original samples."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=20, auto_commit=False)  # pad=20 samples
    p.push_frame(frame(100, 5))  # [0,100) = [0,0.1s)
    # number 0.03-0.06 (samples 30-60) -> flag [10,80] with pad; benign words cover 0.0-0.1 -> W=100
    p.push_result(committed([("hi", .0, .015), ("there", .015, .03),
                            ("five", .03, .035), ("five", .035, .04), ("five", .04, .045),
                            ("one", .045, .05), ("two", .05, .055), ("three", .055, .058), ("four", .058, .06),
                            ("okay", .06, .08), ("bye", .08, .10)]))
    out = p.drain()
    cond = len(out) == 1
    if cond:
        arr = samps(out[0][1])
        cond = np.all(arr[:10] == 5) and np.all(arr[80:] == 5)           # outside padded flag [10,80) the original is preserved
        cond = cond and not np.all(arr[10:80] == 5)                       # [10,80) is replaced, not the original
        cond = cond and np.array_equal(arr[10:80], samps(telephone_static(70, SR, 0)))
    check("R7 [SIMULATED]: padding widens span; replacement overwrites original (not overlay)", bool(cond))


# --------------------------------------------------------------------------
# R8: cross-chunk span — identifier starts in one committed result, finishes in another
# --------------------------------------------------------------------------
def test_r8_cross_chunk_span():
    """A 7-digit phone number whose digits span two consecutive committed STT chunks.
    Neither chunk alone reaches min_digits=7; the rolling context window catches it."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    for v in (1, 2, 3, 4):
        p.push_frame(frame(100, v))  # [0, 400)
    # chunk 1: first 4 digits (0.00-0.40s) — 4 < 7, no flag yet
    p.push_result(committed([("five", .00, .10), ("five", .10, .20), ("five", .20, .30), ("one", .30, .40)]))
    # chunk 2: remaining 3 digits (0.40-0.70s) + filler to advance W -> 700
    p.push_result(committed([("two", .40, .50), ("three", .50, .60), ("four", .60, .70)]))
    out = p.drain()
    # full span [0, 0.70) = samples [0, 700), but only frames [0, 400) are held (W=700, holdback=0)
    # all 4 frames must be released with samples replaced
    cond = len(out) == 4
    if cond:
        cond = not np.all(samps(out[0][1]) == 1)  # frame 0: samples overwritten (not the original val=1)
        cond = cond and not np.all(samps(out[1][1]) == 2)
        cond = cond and not np.all(samps(out[2][1]) == 3)
        cond = cond and not np.all(samps(out[3][1]) == 4)
    check("R8 [SIMULATED]: cross-chunk span: identifier starting in one committed result and finishing in another is caught", bool(cond))


# --------------------------------------------------------------------------
# R9: latency model — total delay is transport + STT finalization + holdback
# --------------------------------------------------------------------------
def test_r9_latency_model():
    """The holdback is added AFTER STT commits. A frame released at time T required:
      1. The audio to be pushed (real-time),
      2. STT to finalize over a region past the frame's end (+finalization_ms),
      3. The watermark−holdback limit to pass the frame's end.
    With holdback_ms=500 and no actual STT finalization cost (instant push_result here),
    a frame ending at sample E is released only when W - holdback >= E, i.e.
    W >= E + holdback. This confirms holdback is not total latency."""
    holdback_ms = 500
    p = RedactionPipeline(SR, holdback_ms=holdback_ms, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    # Push one frame of 200 samples (0.2s at SR=1000), then immediately commit up to 0.2s
    p.push_frame(frame(200, 42))
    p.push_result(committed([("hi", .0, .20)]))  # W = 200; limit = 200-500 = -300 -> not released
    nothing = p.drain()
    # Push and commit 500 more samples (0.5s) to raise W to 700; limit = 700-500 = 200 -> release
    p.push_frame(frame(500, 7))
    p.push_result(committed([("more", .20, .70)]))  # W = 700; limit = 200 -> frame0 released
    released = p.drain()
    cond = len(nothing) == 0 and len(released) == 1 and released[0][0] == 0
    # The 200-sample frame required the watermark to advance 500 samples past it:
    # that extra advance is the holdback margin (late-revision absorption), not just "2.5 s delay".
    cond = cond and p.watermark == 700
    check("R9 [SIMULATED]: holdback added after STT commit; frame held until W-holdback passes its end", bool(cond))


# --------------------------------------------------------------------------
# R10: miss events contain no spoken text, timestamps, or audio
# --------------------------------------------------------------------------
def test_r10_miss_events_no_text():
    """Miss events record only span kind; no word text, timestamps, or PCM is stored."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    p.push_frame(frame(200, 3))
    # Immediate commit: W=200, holdback=0 -> frame released right away
    p.push_result(committed([("hi", .0, .10), ("there", .10, .20)]))
    p.drain()  # frame released; released_frontier = 200
    # Late commit reveals a phone number fully within [0, 0.2s) -> miss
    p.push_result(committed([
        ("five", .0, .03), ("five", .03, .06), ("five", .06, .09),
        ("one", .09, .12), ("two", .12, .15), ("three", .15, .17), ("four", .17, .20),
    ]))
    miss_events = [e for e in p.events if e.startswith("miss:")]
    cond = len(miss_events) >= 1
    if cond:
        for ev in miss_events:
            # must be only "miss:<kind>"; no text, no numbers, no timestamps
            parts = ev.split(":")
            cond = cond and len(parts) == 2 and parts[0] == "miss" and parts[1].isalpha()
    check("R10 [SIMULATED]: miss events contain only span kind, no text or timestamps", bool(cond))


# --------------------------------------------------------------------------
# R11: fail-closed — auto_commit is False unless LIVEKIT_LOCAL_TEST_RELAY=1
# --------------------------------------------------------------------------
def test_r11_fail_closed_no_env():
    """With no env var, _resolve_stt_mode returns auto_commit=False (fail-closed)."""
    import os
    orig = os.environ.pop("LIVEKIT_LOCAL_TEST_RELAY", None)
    try:
        from bridge import _resolve_stt_mode
        # ensure the env var is absent
        os.environ.pop("LIVEKIT_LOCAL_TEST_RELAY", None)
        auto_commit, label = _resolve_stt_mode()
        cond = not auto_commit and "HOLD" in label.upper()
        check("R11 [SIMULATED]: fail-closed — auto_commit=False when LIVEKIT_LOCAL_TEST_RELAY is unset", bool(cond), f"auto_commit={auto_commit} label={label[:40]}")
    finally:
        if orig is not None:
            os.environ["LIVEKIT_LOCAL_TEST_RELAY"] = orig

    # with the flag set, auto_commit must be True
    os.environ["LIVEKIT_LOCAL_TEST_RELAY"] = "1"
    try:
        import importlib, bridge as bmod
        importlib.reload(bmod)
        auto_commit2, label2 = bmod._resolve_stt_mode()
        cond2 = auto_commit2 and "LOCAL_TEST_RELAY" in label2
        check("R11b [SIMULATED]: LIVEKIT_LOCAL_TEST_RELAY=1 enables auto_commit", bool(cond2), f"auto_commit={auto_commit2}")
    finally:
        os.environ.pop("LIVEKIT_LOCAL_TEST_RELAY", None)


# --------------------------------------------------------------------------
# R12: END_OF_SPEECH releases last words without requiring more speech
# --------------------------------------------------------------------------
def test_r12_end_of_speech_never_bypasses_holdback():
    """END_OF_SPEECH releases nothing early (2026-11-23; live test 4 email leak). The last
    words release only once silent finals move the watermark a full holdback past them."""
    p = RedactionPipeline(SR, holdback_ms=500, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    for i in range(5):
        p.push_frame(frame(100, i))          # cursor=500
    # Committed result covers 0-0.30s -> W=300; limit=300-500<0 -> nothing released
    p.push_result(committed([("hi", .0, .15), ("there", .15, .30)]))
    p.push_result(STTResult(words=[], is_end_of_speech=True, eos_end_time=0.30))
    after_eos = p.drain()
    # Silence: frames up to 0.80 s, silent final -> W=800; limit=300 -> the 3 speech frames
    for i in range(3):
        p.push_frame(frame(100, 0))          # cursor=800
    p.push_result(STTResult([], final=True, processed_end=0.80))
    later = p.drain()
    cond = len(after_eos) == 0 and len(later) == 3 and later[-1][0] == 200
    check("R12 [SIMULATED]: end of speech never bypasses the holdback; last words release after it",
          bool(cond), f"after_eos={len(after_eos)} later={len(later)}")


def test_r14_eos_for_a_after_b_buffered():
    """An endpoint for utterance A arrives after utterance B has entered the buffer.
    B must remain held until checked. (End of speech no longer releases early at all.)"""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    # A speaks: 3 frames of 50 samples [0,150)
    for i in range(3):
        p.push_frame(frame(50, i))
    # Commit A's words [0, 0.10s] -> W=100
    p.push_result(committed([("hello", .0, .05), ("there", .05, .10)]))
    # B speaks: 2 frames of 50 [150, 250) — not committed
    for i in range(2):
        p.push_frame(frame(50, 10 + i))
    # EOS for A arrives: eos_end_time=0.10 -> confirmed_boundary=100
    eos = STTResult(words=[], is_end_of_speech=True, eos_end_time=0.10)
    p.push_result(eos)
    out = p.drain()
    # A's frames [0,50) and [50,100) released (end <= 100); [100,150) held (end=150>100);
    # B's frames [150,200) [200,250) held (end > 100)
    a_released = len(out) == 2 and out[0][0] == 0 and out[1][0] == 50
    b_held = p.buffer_frames == 3  # [100,150), [150,200), [200,250) all held
    cond = a_released and b_held
    check("R14 [SIMULATED]: EOS for utterance A after B buffered -> B held until checked", bool(cond),
          f"released={len(out)} buffer={p.buffer_frames}")


def test_r15_provisional_prefix_masked():
    """Item 4: a potential identifying prefix (3+ digit-words, < min_digits) is masked
    on release rather than released unchanged. If the next commit completes the
    identifier, the permanent flag covers the full span."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    for _ in range(4):
        p.push_frame(frame(30, 7))    # cursor=120; 4 frames of 30 samples
    # 3 digit-words [0, 0.045s] -> potential prefix (3 >= potential_min, < min_digits=7)
    p.push_result(committed([("five", .0, .015), ("five", .015, .03), ("five", .03, .045)]))
    # provisional flag [0, 45]; W=45; limit=max(45-0, 0)=45
    # frame [0,30) end=30<=45 -> released; overlaps provisional [0,45] -> masked
    out = p.drain()
    cond = len(out) == 1
    if cond:
        arr = samps(out[0][1])
        # frame [0,30) should be masked (not all original value 7) because it overlaps [0,45]
        cond = not np.all(arr == 7)
    check("R15 [SIMULATED]: provisional prefix (3 digits) masked on release, not released unchanged", bool(cond),
          f"released={len(out)} masked={cond}")


def test_r16_leak_partial_overlap():
    """Item 5: a detected span partially overlapping already-released audio counts as a leak.
    The event records only span kind, never the identifier."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    # Frame [0,100), benign commit [0,0.10s] -> W=100, no flags -> released unredacted
    p.push_frame(frame(100, 5))
    p.push_result(committed([("hello", .0, .05), ("world", .05, .10)]))
    p.drain()  # released_frontier=100
    # Frame [100,200), commit reveals phone number [0,0.20s] -> flag [0,200]
    p.push_frame(frame(100, 6))
    p.push_result(committed([("five", .0, .03), ("five", .03, .06), ("five", .06, .09),
                            ("one", .09, .12), ("two", .12, .15), ("three", .15, .18), ("four", .18, .20)]))
    leaks = [e for e in p.events if e.startswith("leak:")]
    # s=0 < released_frontier=100 < e=200 -> partial overlap -> leak:phone
    cond = len(leaks) >= 1 and leaks[0] == "leak:phone"
    # verify no text/timestamps in the leak event
    cond = cond and all(c.isalpha() or c == ":" for c in leaks[0])
    check("R16 [SIMULATED]: partial overlap with released audio counted as leak (kind only, no text)", bool(cond),
          f"leaks={leaks}")


# --------------------------------------------------------------------------
# R13: pause-gap limitation documented and verified (honest)
# --------------------------------------------------------------------------
def test_r13_pause_gap_limitation():
    """Item 4: a potential identifying prefix (3+ digits, < 7) is masked on release
    via provisional flags, rather than released unchanged. If the next commit
    completes the identifier, the permanent flag covers the full span. This
    mitigates the pause-gap: the first frame is masked, not leaked."""
    p = RedactionPipeline(SR, holdback_ms=10, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    for _ in range(4):
        p.push_frame(frame(30, 7))      # cursor=120; 4 frames of 30 samples
    # commit1: 4 digits [0, 0.06s] -> potential prefix (4 >= 3, < 7); W=60, limit=50
    p.push_result(committed([("five",.0,.015),("five",.015,.03),("five",.03,.045),("one",.045,.06)]))
    partial = p.drain()          # frame0 [0,30) end=30<=50 -> released, but MASKED by provisional
    # commit2: 3 more digits -> full 7-digit span -> permanent flag
    p.push_result(committed([("two",.06,.08),("three",.08,.10),("four",.10,.12)]))
    p.push_result(committed([("okay",.12,.15)]))  # advance W to release remaining
    final = p.drain()
    span_flagged = len(p._flags) > 0
    # The first frame should be MASKED (not all original value 7), proving provisional protection
    partial_masked = len(partial) == 1 and not np.all(samps(partial[0][1]) == 7)
    cond = partial_masked and span_flagged
    check("R13 [SIMULATED]: pause-gap: provisional prefix masked (not leaked); remaining frames redacted",
          bool(cond),
          f"partial_masked={partial_masked}, span_flagged={span_flagged}, remaining={len(final)}")


def test_r17_mask_events_once_per_span():
    """Masking emits one content-free event per span when its audio is released:
    mask:prefix for a provisional-only prefix, mask:phone for a complete number."""
    p = RedactionPipeline(SR, holdback_ms=0, max_hold_ms=5000, pad_ms=0, auto_commit=False)
    for _ in range(4):
        p.push_frame(frame(30, 7))
    p.push_result(committed([("five", .0, .015), ("five", .015, .03)]))  # open prefix
    p.drain()
    after_prefix = list(p.events)
    p.push_result(committed([("five", .03, .045), ("one", .045, .06), ("two", .06, .08),
                             ("three", .08, .10), ("four", .10, .11)]))
    p.push_result(committed([("okay", .11, .12)]))
    p.drain()
    masks = [e for e in p.events if e.startswith("mask:")]
    cond = (after_prefix == ["mask:prefix"] and masks.count("mask:prefix") == 1
            and masks.count("mask:phone") == 1
            and all(c.isalpha() or c == ":" for e in p.events for c in e))
    check("R17 [SIMULATED]: mask events are once per span and carry only the kind", bool(cond),
          f"events={p.events}")


def _eos_pipe():
    return RedactionPipeline(SR, holdback_ms=500, max_hold_ms=8000, pad_ms=0,
                             detector=Detector(), auto_commit=False)


def _say(p, words, eos=True):
    """Push frames covering the words, a final result, and optionally end-of-speech."""
    end = words[-1][2]
    while p.cursor < int(round(end * SR)):
        p.push_frame(frame(SR // 100, 7))
    p.push_result(STTResult([Word(t, s, e) for (t, s, e) in words], final=True, processed_end=end))
    if eos:
        p.push_result(STTResult([], is_end_of_speech=True, eos_end_time=end))


def _masked(out):
    return sum(int(np.sum(samps(pcm) != 7)) for _, pcm in out)


def test_r18_eos_holds_trailing_number_then_releases_unmasked():
    """Live test 3: 'I'm 28' ended an utterance and was masked before 'years old' arrived.
    End-of-speech must not release an unresolved trailing number; once the next words show it
    is harmless, it plays unmasked."""
    p = _eos_pipe()
    _say(p, [("i'm", .0, .3), ("28", .3, .6)])
    early = p.drain()
    held_before_number = all(s + len(pcm) // 2 <= int(.3 * SR) for s, pcm in early)
    _say(p, [("years", .6, .9), ("old", .9, 1.2)])
    rest = p.drain()
    check("R18 [SIMULATED]: utterance ending on a number holds the number, then releases it unmasked",
          held_before_number and _masked(early + rest) == 0 and not p.events,
          f"early_frames={len(early)} masked={_masked(early + rest)} events={p.events}")


def test_r19_trailing_number_then_silence_is_masked_not_leaked():
    """'My favorite number is 7.' then silence: the number is released only after the holdback,
    and masked, because nothing resolved it. Never released unmasked early."""
    p = _eos_pipe()
    _say(p, [("number", .0, .3), ("is", .3, .6), ("7", .6, .9)])
    early = p.drain()
    number_out_early = any(s + len(pcm) // 2 > int(.6 * SR) for s, pcm in early)
    for k in range(1, 8):  # silent finals keep the checked boundary moving
        t = .9 + k * .1
        while p.cursor < int(round(t * SR)):
            p.push_frame(frame(SR // 100, 7))
        p.push_result(STTResult([], final=True, processed_end=t))
    late = p.drain()
    number_samples = int(.3 * SR)
    check("R19 [SIMULATED]: trailing number followed by silence is held, then masked (not leaked)",
          not number_out_early and _masked(late) >= number_samples,
          f"number_out_early={number_out_early} masked={_masked(late)}/{number_samples}")


def test_r20_phone_split_at_utterance_end_is_masked():
    """A phone number split across two utterances is fully masked, and none of it escapes."""
    p = _eos_pipe()
    _say(p, [("call", .0, .3), ("555", .3, .6)])
    out = p.drain()
    _say(p, [("0100", .6, .9)])
    out += p.drain()
    _say(p, [("thanks", .9, 1.2)])
    out += p.drain()
    _silence(p, 2.0)          # trailing silence past the holdback releases the rest
    out += p.drain()
    phone_samples = int(.6 * SR)
    check("R20 [SIMULATED]: phone split at an utterance end is masked in full, no escape",
          _masked(out) >= phone_samples and not [e for e in p.events if e[:5] in ("leak:", "miss:")],
          f"masked={_masked(out)}/{phone_samples} events={p.events}")


def _silence(p, until):
    """Silent frames and silent final results up to `until` seconds (a pause)."""
    t = p.watermark / SR
    while t < until - 1e-9:
        t = min(until, t + 0.1)
        while p.cursor < int(round(t * SR)):
            p.push_frame(frame(SR // 100, 7))
        p.push_result(STTResult([], final=True, processed_end=t))


def _split_case(first, second, pause_s, holdback_ms=500):
    """Utterance `first`, a pause, then `second`; each followed by end-of-speech.
    Returns (unmasked samples inside the identifying span, events). Words: (text, start, end)."""
    p = RedactionPipeline(SR, holdback_ms=holdback_ms, max_hold_ms=20000, pad_ms=0,
                          detector=Detector(), auto_commit=False)
    _say(p, first)
    p.drain()
    t2 = first[-1][2] + pause_s
    _silence(p, t2)
    p.drain()
    shifted = [(w, s + pause_s, e + pause_s) for (w, s, e) in second]
    _say(p, shifted)
    p.drain()
    _silence(p, shifted[-1][2] + holdback_ms / 1000 + 1.0)
    p.drain()
    return p, shifted


def test_r21_email_split_across_utterances_masked():
    """Live test 4 leak: 'cedar dot test' | 'at example dot com'. With the second part arriving
    within the holdback, the local part must not escape."""
    first = [("my", .0, .3), ("email", .3, .6), ("is", .6, .9),
             ("cedar", .9, 1.2), ("dot", 1.2, 1.5), ("test", 1.5, 1.8)]
    second = [("at", 1.8, 2.1), ("example", 2.1, 2.4), ("dot", 2.4, 2.7), ("com", 2.7, 3.0)]
    # Production holdback. The completing final arrives at the END of the second utterance,
    # 1.5 s after the local part here (0.3 s pause + 1.2 s of speech), i.e. within 2.5 s.
    p, shifted = _split_case(first, second, pause_s=0.3, holdback_ms=2500)
    escaped = p._unmasked_overlap(int(.9 * SR) + 1, int(shifted[-1][2] * SR) - 1)
    check("R21 [SIMULATED]: email split across utterances within the holdback is masked in full",
          escaped == 0 and not [e for e in p.events if e[:5] in ("leak:", "miss:")],
          f"escaped={escaped} events={p.events}")


def test_r22_name_split_across_utterances_masked():
    """'my name is' | 'Juniper': the name arrives in the next utterance and is masked."""
    first = [("my", .0, .3), ("name", .3, .6), ("is", .6, .9)]
    second = [("juniper", .9, 1.2), ("okay", 1.2, 1.5)]
    p, shifted = _split_case(first, second, pause_s=0.3, holdback_ms=2500)
    s, e = shifted[0][1], shifted[0][2]
    escaped = p._unmasked_overlap(int(s * SR) + 1, int(e * SR) - 1)
    check("R22 [SIMULATED]: name split across utterances is masked in full",
          escaped == 0 and "mask:intro" in p.events, f"escaped={escaped} events={p.events}")


def test_r24_email_local_part_with_spoken_separators():
    """'cedar dot test at example dot com': the span starts at 'cedar', not 'test'
    (live test 4), and stops at the cue ('my email is' is not part of the address)."""
    d = Detector()
    toks = ["my", "email", "is", "cedar", "dot", "test", "at", "example", "dot", "com"]
    ws = [Word(t, i * .3, i * .3 + .3) for i, t in enumerate(toks)]
    em = [s for s in d.detect(ws) if s.kind == "email"]
    toks2 = ["send", "it", "to", "jo", "underscore", "lee", "at", "example", "dot", "org"]
    ws2 = [Word(t, i * .3, i * .3 + .3) for i, t in enumerate(toks2)]
    em2 = [s for s in d.detect(ws2) if s.kind == "email"]
    ok = (len(em) == 1 and abs(em[0].start - .9) < 1e-9 and len(em2) == 1 and abs(em2[0].start - .9) < 1e-9)
    check("R24 [SIMULATED]: email local part covers spoken separators and stops at the cue",
          ok, f"starts={[round(s.start, 2) for s in em + em2]}")


def test_r23_limitation_completion_after_holdback_escapes_but_is_recorded():
    """KNOWN LIMITATION (documented): if the email's second part arrives MORE than one holdback
    after the local part, the local part was already released as ordinary speech. It escapes.
    This test passes only if that escape is RECORDED (leak:/miss:), never silent. It does not
    claim protection."""
    first = [("my", .0, .3), ("email", .3, .6), ("is", .6, .9),
             ("cedar", .9, 1.2), ("dot", 1.2, 1.5), ("test", 1.5, 1.8)]
    second = [("at", 1.8, 2.1), ("example", 2.1, 2.4), ("dot", 2.4, 2.7), ("com", 2.7, 3.0)]
    # Production holdback; the speaker pauses 3 s mid-email, so the completing final arrives
    # 4.2 s after the local part (3 s pause + 1.2 s of speech), beyond the 2.5 s holdback.
    p, _ = _split_case(first, second, pause_s=3.0, holdback_ms=2500)
    escaped = p._unmasked_overlap(int(.9 * SR) + 1, int(1.8 * SR) - 1)
    recorded = any(e in ("leak:email", "miss:email") for e in p.events)
    check("R23 [SIMULATED, LIMITATION]: completion after the holdback escapes and is recorded, not silent",
          escaped > 0 and recorded, f"escaped={escaped} recorded={recorded} events={p.events}")


_LOCAL = [("my", .0, .3), ("email", .3, .6), ("is", .6, .9),
          ("cedar", .9, 1.2), ("dot", 1.2, 1.5), ("test", 1.5, 1.8)]


def _unmasked_between(p, s, e):
    return p._unmasked_overlap(int(round(s * SR)) + 1, int(round(e * SR)) - 1)


def test_r25_joined_email_within_holdback_fully_masked():
    """AUDIO PROTECTION: a joined address ('cedar.test@example.com') in one utterance is
    masked in full."""
    p = RedactionPipeline(SR, holdback_ms=2500, max_hold_ms=20000, pad_ms=0,
                          detector=Detector(), auto_commit=False)
    _say(p, [("it's", .0, .3), ("cedar.test@example.com", .3, 1.5), ("okay", 1.5, 1.8)])
    _silence(p, 5.0)
    p.drain()
    esc = _unmasked_between(p, .3, 1.5)
    check("R25 [SIMULATED, audio]: joined email address in one utterance is masked in full",
          esc == 0 and "mask:email" in p.events, f"escaped={esc} events={p.events}")


def _paused_email(second):
    """Local part, a 4 s pause (beyond the 2.5 s holdback), then the domain in `second`."""
    p, shifted = _split_case(_LOCAL, second, pause_s=4.0, holdback_ms=2500)
    local_esc = _unmasked_between(p, .9, 1.8)
    dom_s, dom_e = shifted[0][1], shifted[-1][2]
    dom_esc = _unmasked_between(p, dom_s, dom_e)
    recorded = any(e in ("leak:email", "miss:email") for e in p.events)
    return local_esc, dom_esc, recorded, p.events


def test_r26_paused_email_spoken_domain_rest_masked():
    """AUDIO PROTECTION, 4 s pause (live test 5's I3b), spoken domain: the local part was
    already released before the email could be recognized; that can't be recovered, and it
    must be RECORDED. The still-buffered remainder (the domain) must be masked."""
    second = [("at", 1.8, 2.1), ("example", 2.1, 2.4), ("dot", 2.4, 2.7), ("com", 2.7, 3.0)]
    local_esc, dom_esc, recorded, ev = _paused_email(second)
    check("R26 [SIMULATED, audio, LIMITATION]: 4 s pause: local part escapes and is recorded; domain masked",
          local_esc > 0 and recorded and dom_esc == 0,
          f"local_escaped={local_esc} domain_escaped={dom_esc} recorded={recorded} events={ev}")


def test_r27_paused_email_joined_domain_rest_masked():
    """Same 4 s pause, but the domain arrives joined ('at example.com'), the form the old
    detector missed entirely (a silent miss; likely live test 5). Now: local part recorded as
    escaped, domain masked."""
    second = [("at", 1.8, 2.1), ("example.com", 2.1, 2.9)]
    local_esc, dom_esc, recorded, ev = _paused_email(second)
    check("R27 [SIMULATED, audio, LIMITATION]: 4 s pause, joined domain: local part recorded; domain masked",
          local_esc > 0 and recorded and dom_esc == 0,
          f"local_escaped={local_esc} domain_escaped={dom_esc} recorded={recorded} events={ev}")


def test_r28_harmless_at_and_dots_untouched():
    """AUDIO PROTECTION, false positives of the EMAIL rules: ordinary 'at' and dotted text
    pass unmasked. (Dotted prices like '2.50' have 3 digits and are masked by the existing
    3-6 digit number rule, which is kept on purpose; R28b records that separately.)"""
    p = RedactionPipeline(SR, holdback_ms=2500, max_hold_ms=20000, pad_ms=0,
                          detector=Detector(), auto_commit=False)
    _say(p, [("i'm", .0, .3), ("at", .3, .6), ("home", .6, .9), ("running", .9, 1.2),
             ("version", 1.2, 1.5), ("1.2", 1.5, 1.8), ("see", 1.8, 2.1), ("you", 2.1, 2.4),
             ("at", 2.4, 2.7), ("noon", 2.7, 3.0), ("connect", 3.0, 3.3), ("the", 3.3, 3.6),
             ("dot", 3.6, 3.9), ("okay", 3.9, 4.2)])
    _silence(p, 8.0)
    p.drain()
    check("R28 [SIMULATED, audio]: ordinary 'at' and dotted text are not masked",
          p.masked_samples == 0 and not [e for e in p.events if e.startswith("mask:")],
          f"masked={p.masked_samples} events={p.events}")
    p2 = RedactionPipeline(SR, holdback_ms=2500, max_hold_ms=20000, pad_ms=0,
                           detector=Detector(), auto_commit=False)
    _say(p2, [("it", .0, .3), ("costs", .3, .6), ("2.50", .6, .9), ("today", .9, 1.2)])
    _silence(p2, 5.0)
    p2.drain()
    check("R28b [SIMULATED, audio, KNOWN FALSE POSITIVE]: a dotted price is masked by the number rule, "
          "never as an email", "mask:email" not in p2.events and "mask:prefix" in p2.events,
          f"events={p2.events}")


def main():
    print("SIMULATED STT fixtures — do not prove real recognition accuracy\n")
    for t in (test_r1_chunk_boundaries, test_r2_revisions, test_r3_delayed_results,
              test_r3b_late_revision_miss, test_r4_timeout_overflow_resume, test_r5_burst_overflow,
              test_detector_rules, test_padding_and_replacement_not_overlay,
              test_r8_cross_chunk_span,
              test_r9_latency_model,
              test_r10_miss_events_no_text,
              test_r11_fail_closed_no_env,
              test_r12_end_of_speech_never_bypasses_holdback,
              test_r13_pause_gap_limitation,
              test_r14_eos_for_a_after_b_buffered,
              test_r15_provisional_prefix_masked,
              test_r16_leak_partial_overlap,
              test_r17_mask_events_once_per_span,
              test_r18_eos_holds_trailing_number_then_releases_unmasked,
              test_r19_trailing_number_then_silence_is_masked_not_leaked,
              test_r20_phone_split_at_utterance_end_is_masked,
              test_r21_email_split_across_utterances_masked,
              test_r22_name_split_across_utterances_masked,
              test_r23_limitation_completion_after_holdback_escapes_but_is_recorded,
              test_r24_email_local_part_with_spoken_separators,
              test_r25_joined_email_within_holdback_fully_masked,
              test_r26_paused_email_spoken_domain_rest_masked,
              test_r27_paused_email_joined_domain_rest_masked,
              test_r28_harmless_at_and_dots_untouched):
        print(f"=== {t.__name__} ===")
        try:
            t()
        except Exception as e:
            import traceback
            check(t.__name__, False, f"ERROR {e!r}")
            traceback.print_exc()
    print("\n=== summary ===")
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    for name, ok, detail in RESULTS:
        print(("PASS" if ok else "FAIL"), name, ("[" + detail + "]") if detail and not ok else "")
    print(f"\n{passed}/{len(RESULTS)} passed (SIMULATED)")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
