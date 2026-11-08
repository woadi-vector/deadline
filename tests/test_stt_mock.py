r"""Deepgram adapter tests against a LOCAL MOCK (no external calls, no billing).

These verify the adapter's protocol handling, budget enforcement, and release-boundary
plumbing. The mock does not recognize speech, so nothing here measures recognition
accuracy, latency, or masking coverage.

Run:  worker\.venv\Scripts\python.exe tests\test_stt_mock.py
"""
import asyncio
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))
sys.path.insert(0, os.path.dirname(__file__))

import mock_deepgram  # noqa: E402
from redaction import RedactionPipeline  # noqa: E402
from stt import DeepgramSTT, UsageLimiter  # noqa: E402

# Set by main() after the mock binds to a free port (port 0). A fixed port made two
# concurrent runs (e.g. two hook firings) collide and fail spuriously.
URL = ""
SR = 48000
FRAME = SR // 100  # 10 ms
SILENCE = b"\x00\x00" * FRAME
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)


def tmp_state() -> str:
    d = tempfile.mkdtemp(prefix="deadline-mock-usage-")
    return os.path.join(d, "usage.json")


async def pump(dg, seconds, pipe=None):
    sent = 0
    for _ in range(int(seconds * 100)):
        if pipe is not None:
            pipe.push_frame(SILENCE)
        ok = await dg.push_audio(SILENCE)
        if not ok:
            break
        sent += 1
        await asyncio.sleep(0)
    return sent


async def s1_mip_opt_out_every_connection():
    params = DeepgramSTT.query_params(SR, 300)
    lim = UsageLimiter(1.0, state_file=tmp_state())
    before = dict(mock_deepgram.STATS)
    a = DeepgramSTT("mock-key", lim, SR, url=URL)
    b = DeepgramSTT("mock-key", lim, SR, url=URL)
    await a.start()
    await b.start()
    await pump(a, 0.2)
    await pump(b, 0.2)
    await a.stop()
    await b.stop()
    new_conn = mock_deepgram.STATS["connections"] - before["connections"]
    new_rej = mock_deepgram.STATS["rejected"] - before["rejected"]
    check("S1 [MOCK]: mip_opt_out=true sent on every connection (mock rejects otherwise)",
          params["mip_opt_out"] == "true" and new_conn == 2 and new_rej == 0,
          f"connections={new_conn} rejected={new_rej}")


async def s2_silent_finals_release_audio():
    lim = UsageLimiter(1.0, state_file=tmp_state())
    dg = DeepgramSTT("mock-key", lim, SR, url=URL)
    pipe = RedactionPipeline(SR, holdback_ms=500, max_hold_ms=4000, pad_ms=0)
    await dg.start()

    async def feed():
        async for r in dg.results():
            pipe.push_result(r)

    t = asyncio.create_task(feed())
    released = 0
    held_max = 0
    for _ in range(300):  # 3 s of silence
        pipe.push_frame(SILENCE)
        await dg.push_audio(SILENCE)
        if pipe.buffered_depth > SR * 1.5 // 1:
            await dg.finalize()
        assert pipe.check_failure() is None, "silence must not trigger discard"
        released += len(pipe.drain())
        held_max = max(held_max, pipe.buffered_depth)
        await asyncio.sleep(0.001)
    await dg.finish()
    await asyncio.sleep(0.05)
    released += len(pipe.drain())
    t.cancel()
    await dg.stop()
    # 3 s pushed, 0.5 s holdback: most of the silence must have been released, none discarded.
    check("S2 [MOCK]: silent final results advance the checked boundary; silence releases, no discard",
          released >= 200 and "hold:discard_backlog" not in pipe.events,
          f"released_frames={released}/300 max_unchecked={held_max / SR:.2f}s")


async def s3_shared_budget_persists_across_restart():
    path = tmp_state()
    lim = UsageLimiter(1.0, state_file=path)
    a = DeepgramSTT("mock-key", lim, SR, url=URL)
    b = DeepgramSTT("mock-key", lim, SR, url=URL)
    await a.start()
    await b.start()
    await pump(a, 1.0)
    await pump(b, 1.0)
    await a.stop()
    await b.stop()
    used = lim.minutes_used
    restarted = UsageLimiter(1.0, state_file=path)  # simulates a worker restart
    check("S3 [MOCK]: one budget aggregates both callers and survives a restart",
          abs(used - 2.0 / 60) < 0.002 and abs(restarted.minutes_used - used) < 1e-9,
          f"used={used * 60:.2f}s after_restart={restarted.minutes_used * 60:.2f}s")


async def s4_exhaustion_stops_active_stream():
    # cap of exactly 1 s of audio at the conservative rate
    lim = UsageLimiter(0.0077 / 60, state_file=tmp_state())
    dg = DeepgramSTT("mock-key", lim, SR, url=URL)
    await dg.start()
    sent = await pump(dg, 3.0)
    closed = dg._ws is None
    refused = False
    try:
        await DeepgramSTT("mock-key", lim, SR, url=URL).start()
    except RuntimeError:
        refused = True
    check("S4 [MOCK]: budget exhaustion closes the ACTIVE stream and refuses new ones",
          sent <= 101 and closed and refused, f"frames_sent={sent} closed={closed} refused={refused}")


async def s5_wall_clock_window():
    path = tmp_state()
    lim = UsageLimiter(1.0, state_file=path, wall_clock_limit_s=1.0)
    not_started = lim.exhausted_reason() is None  # no window before first stream
    dg = DeepgramSTT("mock-key", lim, SR, url=URL)
    await dg.start()  # window starts here
    await asyncio.sleep(1.1)
    ok = not await dg.push_audio(SILENCE)
    restarted = UsageLimiter(1.0, state_file=path, wall_clock_limit_s=1.0)
    check("S5 [MOCK]: wall-clock window starts at first stream, stops it, and persists",
          not_started and ok and restarted.exhausted_reason() == "wall-clock test limit reached",
          f"reason_after_restart={restarted.exhausted_reason()}")


async def s6_authorized_new_window_preserves_usage():
    """A named window (STT_TEST_WINDOW) opens a fresh wall-clock window without resetting
    usage or the original window, and can't be reopened once used."""
    import json
    path = tmp_state()
    orig_start = time.time() - 3600  # original window long exhausted
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"total_minutes": 9.842, "session_started_at": orig_start}, f)
    legacy = UsageLimiter(1.0, state_file=path, wall_clock_limit_s=300)
    legacy_blocked = legacy.exhausted_reason() == "wall-clock test limit reached"

    lim = UsageLimiter(1.0, state_file=path, wall_clock_limit_s=1.0, window_id="w2")
    open_before = lim.exhausted_reason() is None
    dg = DeepgramSTT("mock-key", lim, SR, url=URL)
    await dg.start()                    # window w2 starts here
    await pump(dg, 0.5)
    await asyncio.sleep(1.1)
    stopped = not await dg.push_audio(SILENCE)
    await dg.stop()
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    reopened = UsageLimiter(1.0, state_file=path, wall_clock_limit_s=1.0, window_id="w2")
    usage_kept = abs(saved["total_minutes"] - (9.842 + 0.5 / 60)) < 0.002
    check("S6 [MOCK]: authorized window opens fresh, keeps cumulative usage and original window, "
          "and can't be reopened",
          legacy_blocked and open_before and stopped and usage_kept
          and saved["session_started_at"] == orig_start and "w2" in saved.get("windows", {})
          and reopened.exhausted_reason() == "wall-clock test limit reached",
          f"total={saved['total_minutes']:.4f} orig_kept={saved['session_started_at'] == orig_start}")

    cap_lim = UsageLimiter(0.0758, state_file=path, wall_clock_limit_s=300, window_id="w3")
    check("S6b [MOCK]: a new window never bypasses the cumulative cap",
          cap_lim.exhausted_reason() == "usage budget exhausted", f"reason={cap_lim.exhausted_reason()}")


async def main():
    print("MOCK Deepgram tests - no external calls; no recognition is measured\n")
    global URL
    runner = await mock_deepgram.start_mock(0)
    host, port = runner.addresses[0][:2]
    URL = f"ws://{host}:{port}/v1/listen"
    try:
        for t in (s1_mip_opt_out_every_connection, s2_silent_finals_release_audio,
                  s3_shared_budget_persists_across_restart, s4_exhaustion_stops_active_stream,
                  s5_wall_clock_window, s6_authorized_new_window_preserves_usage):
            try:
                await t()
            except Exception as e:
                check(t.__name__, False, f"ERROR {e!r}")
    finally:
        await runner.cleanup()
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n{passed}/{len(RESULTS)} passed (MOCK)")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
