r"""Phase 1 gate tests: server-enforced isolation + failure hold.

Run with the worker venv and a running local LiveKit server:

    cd worker
    $env:LIVEKIT_URL='ws://localhost:7880'
    $env:LIVEKIT_API_KEY='devkey'; $env:LIVEKIT_API_SECRET='<secret>'
    ..\.venv\Scripts\python.exe ..\tests\test_isolation.py

Covers (see .kiro/specs/anonymous-call/tasks.md Phase 1):
  A  attacker cannot subscribe to the partner's raw mic in ingest (canSubscribe=false)  [AC-2]
  B  caller cannot publish in playout (canPublish=false)                                [AC-2]
  C  both callers receive audio only through the worker (pass-through)                  [AC-1]
  D  worker failure holds output (no bypass) then resumes from a fresh boundary         [AC-4]
"""
import asyncio
import os
import sys
import time

import numpy as np

# make the worker package importable (tokens, bridge)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

from livekit import rtc  # noqa: E402

import tokens  # noqa: E402
from bridge import BridgeWorker  # noqa: E402

SAMPLE_RATE = 48000
FRAME_SAMPLES = 480  # 10ms @ 48kHz


class Env:
    def __init__(self):
        self.url = os.environ.get("LIVEKIT_URL", "ws://localhost:7880")
        self.key = os.environ.get("LIVEKIT_API_KEY")
        self.secret = os.environ.get("LIVEKIT_API_SECRET")
        if not (self.key and self.secret):
            raise SystemExit("set LIVEKIT_API_KEY and LIVEKIT_API_SECRET in the environment")


RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    status = "PASS" if cond else "FAIL"
    extra = f"  [{detail}]" if (detail and not cond) else (f"  ({detail})" if detail else "")
    print(f"{status}  {name}{extra}")


async def connect(url, token, auto_subscribe=True):
    room = rtc.Room()
    await room.connect(url, token, rtc.RoomOptions(auto_subscribe=auto_subscribe))
    return room


async def publish_audio(room, name="mic"):
    """Publish a synthetic audio track (silence frames, DTX off so frames flow)."""
    source = rtc.AudioSource(SAMPLE_RATE, 1, queue_size_ms=2000)
    track = rtc.LocalAudioTrack.create_audio_track(name, source)
    pub = await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE, dtx=False)
    )
    stop = asyncio.Event()

    async def pump():
        try:
            while not stop.is_set():
                await source.capture_frame(rtc.AudioFrame.create(SAMPLE_RATE, 1, FRAME_SAMPLES))
                await asyncio.sleep(0.0095)
        except asyncio.CancelledError:
            pass

    task = asyncio.create_task(pump())
    return source, pub, stop, task


class FrameCounter:
    """Counts received audio frames per track sid on a room."""

    def __init__(self):
        self.counts: dict[str, int] = {}
        self._tasks: set[asyncio.Task] = set()

    def attach(self, room):
        room.on("track_subscribed", self._on_sub)

    def _on_sub(self, track, publication, participant):
        if isinstance(track, rtc.RemoteAudioTrack):
            t = asyncio.create_task(self._count(track, publication.sid))
            self._tasks.add(t)
            t.add_done_callback(self._tasks.discard)

    async def _count(self, track, sid):
        stream = rtc.AudioStream(track)
        try:
            async for _frame in stream:
                self.counts[sid] = self.counts.get(sid, 0) + 1
        except Exception:
            pass

    def total(self) -> int:
        return sum(self.counts.values())

    async def close(self):
        for t in list(self._tasks):
            t.cancel()


# --------------------------------------------------------------------------
# helpers: identifiable (non-silent) test audio + frequency analysis
# --------------------------------------------------------------------------
async def publish_tone(room, freq, name="mic"):
    """Publish a continuous sine tone at `freq` Hz (distinct, non-silent audio)."""
    source = rtc.AudioSource(SAMPLE_RATE, 1, queue_size_ms=2000)
    track = rtc.LocalAudioTrack.create_audio_track(name, source)
    pub = await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE, dtx=False)
    )
    stop = asyncio.Event()

    async def pump():
        n = 0
        try:
            while not stop.is_set():
                idx = np.arange(n, n + FRAME_SAMPLES) / SAMPLE_RATE
                wave = (np.sin(2 * np.pi * freq * idx) * 20000).astype("<i2")
                await source.capture_frame(rtc.AudioFrame(wave.tobytes(), SAMPLE_RATE, 1, FRAME_SAMPLES))
                n += FRAME_SAMPLES
                await asyncio.sleep(0.0095)
        except asyncio.CancelledError:
            pass

    task = asyncio.create_task(pump())
    return source, pub, stop, task


class FrameCollector:
    """Collects received PCM bytes (one track) for frequency analysis."""

    def __init__(self):
        self.pcm = bytearray()
        self.sample_rate = SAMPLE_RATE
        self._tasks: set[asyncio.Task] = set()

    def attach(self, room):
        room.on("track_subscribed", self._on_sub)

    def _on_sub(self, track, publication, participant):
        if isinstance(track, rtc.RemoteAudioTrack):
            t = asyncio.create_task(self._collect(track))
            self._tasks.add(t)
            t.add_done_callback(self._tasks.discard)

    async def _collect(self, track):
        stream = rtc.AudioStream(track)
        try:
            async for ev in stream:
                f = ev.frame
                self.sample_rate = f.sample_rate
                self.pcm.extend(f.data)
        except Exception:
            pass

    async def close(self):
        for t in list(self._tasks):
            t.cancel()


def dominant_freq(pcm: bytes, sample_rate: int) -> tuple[float, float]:
    """Return (dominant frequency in Hz, RMS) of collected PCM (16-bit mono)."""
    if len(pcm) < 2048:
        return 0.0, 0.0
    a = np.frombuffer(bytes(pcm), dtype="<i2").astype(np.float64)
    a = a - a.mean()
    rms = float(np.sqrt(np.mean(a ** 2)))
    spectrum = np.abs(np.fft.rfft(a))
    freqs = np.fft.rfftfreq(len(a), 1.0 / sample_rate)
    if len(freqs) <= 2:
        return 0.0, rms
    bin_hz = freqs[1] - freqs[0]
    lo = max(1, int(50 / bin_hz))
    peak = lo + int(np.argmax(spectrum[lo:]))
    return float(freqs[peak]), rms


# --------------------------------------------------------------------------
# A: ingest isolation â€” canSubscribe=false blocks subscribing to raw mic
# --------------------------------------------------------------------------
async def test_a_ingest_isolation(env: Env):
    room = f"ing-A-{int(time.time() * 1000)}"
    # caller B publishes its mic in the ingest room
    b = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=room, identity="callee-B", name="Maple"))
    _src, _pub, stop_b, pump_b = await publish_audio(b)

    # attacker joins the SAME ingest room with a caller token (canSubscribe=false)
    a = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=room, identity="attacker", name="Attacker"))
    delivered_audio = []
    denied = []
    a.on("track_subscribed", lambda t, p, par: delivered_audio.append((par.identity, type(t).__name__)))
    a.on("track_subscription_failed", lambda par, sid, err: denied.append((par.identity, sid, err)))

    await asyncio.sleep(3.5)

    b_view = a.remote_participants.get("callee-B")
    saw_pub = False
    if b_view is not None:
        for p in b_view.track_publications.values():
            if getattr(p, "kind", None) == rtc.TrackKind.KIND_AUDIO or isinstance(getattr(p, "track", None), rtc.RemoteAudioTrack):
                saw_pub = True

    got_audio = any(t.__name__ == "RemoteAudioTrack" for _, t in delivered_audio)
    cond = saw_pub and not got_audio  # the track exists, but the attacker received none of it
    check("A: attacker cannot subscribe to partner raw mic (canSubscribe=false)", cond,
          f"saw_pub={saw_pub} audio_delivered={got_audio} denied={len(denied)}")

    stop_b.set()
    pump_b.cancel()
    await b.disconnect()
    await a.disconnect()


# --------------------------------------------------------------------------
# B: playout publish blocked â€” canPublish=false
# --------------------------------------------------------------------------
async def test_b_playout_publish_blocked(env: Env):
    room = f"play-B-{int(time.time() * 1000)}"
    a = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=room, identity="attacker", name="Attacker"))
    source = rtc.AudioSource(SAMPLE_RATE, 1, queue_size_ms=1000)
    track = rtc.LocalAudioTrack.create_audio_track("fake", source)
    raised = False
    err = ""
    try:
        await a.local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE, dtx=False))
    except Exception as e:  # noqa: BLE001
        raised = True
        err = repr(e)[:80]
    await asyncio.sleep(1.0)
    pubs = list(a.local_participant.track_publications.values())
    cond = raised or len(pubs) == 0
    check("B: caller cannot publish in playout (canPublish=false)", cond, f"raised={raised} pubs={len(pubs)} {err}")
    await a.disconnect()


# --------------------------------------------------------------------------
# C: pass-through â€” both callers hear only the worker's processed track
# --------------------------------------------------------------------------
async def test_c_passthrough(env: Env):
    base = f"C-{int(time.time() * 1000)}"
    ingest, playout = base, base + "-out"
    wk = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk.start()

    a_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-A", name="Cedar"))
    a_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
    b_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-B", name="Maple"))
    b_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-B", name="Maple"))

    _s1, _p1, st1, pm1 = await publish_audio(a_ing)
    _s2, _p2, st2, pm2 = await publish_audio(b_ing)

    fc_a = FrameCounter(); fc_a.attach(a_out)
    fc_b = FrameCounter(); fc_b.attach(b_out)
    await asyncio.sleep(6.5)

    af = fc_a.total()
    bf = fc_b.total()
    # each caller should receive exactly one audio track (the worker's output for them)
    a_tracks = len(fc_a.counts)
    b_tracks = len(fc_b.counts)
    cond = af > 0 and bf > 0 and a_tracks == 1 and b_tracks == 1
    check("C: both callers receive processed audio only via the worker", cond,
          f"A_frames={af} B_frames={bf} A_tracks={a_tracks} B_tracks={b_tracks}")

    for s in (st1, st2):
        s.set()
    pm1.cancel(); pm2.cancel()
    await asyncio.gather(*[fc.close() for fc in (fc_a, fc_b)])
    for r in (a_ing, a_out, b_ing, b_out):
        await r.disconnect()
    await wk.stop()


# --------------------------------------------------------------------------
# D: failure hold â€” worker down holds output (no bypass), then resumes fresh
# --------------------------------------------------------------------------
async def test_d_failure_hold(env: Env):
    base = f"D-{int(time.time() * 1000)}"
    ingest, playout = base, base + "-out"
    wk = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk.start()

    a_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-A", name="Cedar"))
    a_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
    b_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-B", name="Maple"))
    b_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-B", name="Maple"))
    _s1, _p1, st1, pm1 = await publish_audio(a_ing)
    _s2, _p2, st2, pm2 = await publish_audio(b_ing)

    fc_a = FrameCounter(); fc_a.attach(a_out)
    await asyncio.sleep(4.5)
    before = fc_a.total()

    # failure: stop the worker
    await wk.stop()
    await asyncio.sleep(1.0)  # drain in-flight frames from the old worker track
    at_drain = fc_a.total()
    await asyncio.sleep(2.5)  # hold window â€” stream must be stopped, no raw bypass
    after_hold = fc_a.total()

    # resume from a fresh worker (empty queues = fresh boundary)
    wk2 = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk2.start()
    await asyncio.sleep(5.0)
    after_resume = fc_a.total()

    was_receiving = before > 0
    held = (after_hold - at_drain) <= 8  # stream stopped during disconnect (hold, no bypass)
    resumed = (after_resume - after_hold) >= 50  # frames flow again from a fresh boundary
    cond = was_receiving and held and resumed
    check("D: worker failure holds (no bypass) then resumes from fresh boundary", cond,
          f"before={before} hold_delta={after_hold - at_drain} resume_delta={after_resume - after_hold}")

    for s in (st1, st2):
        s.set()
    pm1.cancel(); pm2.cancel()
    await fc_a.close()
    for r in (a_ing, a_out, b_ing, b_out):
        await r.disconnect()
    await wk2.stop()


# --------------------------------------------------------------------------
# E: identifiable audio â€” relay carries a real tone, each caller hears only partner
# --------------------------------------------------------------------------
async def test_e_identifiable_audio(env: Env):
    base = f"E-{int(time.time() * 1000)}"
    ingest, playout = base, base + "-out"
    wk = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk.start()

    a_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-A", name="Cedar"))
    a_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
    b_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-B", name="Maple"))
    b_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-B", name="Maple"))

    # caller A publishes 440 Hz; caller B publishes 660 Hz (distinguishable tones)
    _s1, _p1, st1, pm1 = await publish_tone(a_ing, 440)
    _s2, _p2, st2, pm2 = await publish_tone(b_ing, 660)

    ca = FrameCollector(); ca.attach(a_out)
    cb = FrameCollector(); cb.attach(b_out)
    await asyncio.sleep(5.0)

    fa, rms_a = dominant_freq(bytes(ca.pcm), ca.sample_rate)
    fb, rms_b = dominant_freq(bytes(cb.pcm), cb.sample_rate)

    # A must hear B's 660 Hz (not A's own 440); B must hear A's 440 Hz (not B's own 660).
    a_hears_b = abs(fa - 660) < 25 and rms_a > 1000 and abs(fa - 440) > 30
    b_hears_a = abs(fb - 440) < 25 and rms_b > 1000 and abs(fb - 660) > 30
    cond = a_hears_b and b_hears_a
    check("E: relay passes identifiable audio; each caller hears only the partner", cond,
          f"A_freq={fa:.0f}Hz rms={rms_a:.0f} B_freq={fb:.0f}Hz rms={rms_b:.0f}")

    for s in (st1, st2):
        s.set()
    pm1.cancel(); pm2.cancel()
    await ca.close(); await cb.close()
    for r in (a_ing, a_out, b_ing, b_out):
        await r.disconnect()
    await wk.stop()


async def _collect_partner_only(room, label):
    """Collect all audio the caller can receive and assert it carries only the partner's
    tone (660 Hz), never the caller's own reflected tone (440 Hz). A modified client also
    explicitly requests every worker audio publication (set_subscribed) â€” its own reflected
    output must still be denied."""
    coll = FrameCollector()
    coll.attach(room)
    await asyncio.sleep(3.5)
    relay = room.remote_participants.get("relay")
    pubs = list(relay.track_publications.values()) if relay else []
    for p in pubs:
        if p.kind == rtc.TrackKind.KIND_AUDIO and not p.subscribed:
            try:
                p.set_subscribed(True)  # explicitly try to subscribe to every worker output
            except Exception:
                pass
    await asyncio.sleep(3.5)
    arr = np.frombuffer(bytes(coll.pcm), dtype="<i2").astype(float)
    ok = len(arr) > 4096
    if ok:
        arr -= arr.mean()
        rms = float(np.sqrt(np.mean(arr ** 2)))
        sp = np.abs(np.fft.rfft(arr))
        freqs = np.fft.rfftfreq(len(arr), 1.0 / coll.sample_rate)
        bin_hz = freqs[1] - freqs[0]

        def magat(f):
            k = int(round(f / bin_hz))
            return float(np.max(sp[max(0, k - 2):k + 3]))

        m660 = magat(660)
        m440 = magat(440)
        peak = freqs[int(np.argmax(sp[2:])) + 2]
        ok = abs(peak - 660) < 25 and rms > 1000 and m660 > 5 * m440  # 660 dominates; 440 negligible (no self-echo)
        detail = f"dom={peak:.0f}Hz rms={rms:.0f} m660={m660:.0f} m440={m440:.0f}"
    else:
        detail = "not enough audio received"
    await coll.close()
    check(label, ok, detail)


async def test_f_own_output_denied(env: Env):
    base = f"F-{int(time.time() * 1000)}"
    ingest, playout = base, base + "-out"
    wk = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk.start()
    a_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-A", name="Cedar"))
    b_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-B", name="Maple"))
    _s1, _p1, st1, pm1 = await publish_tone(a_ing, 440)   # A's own tone
    _s2, _p2, st2, pm2 = await publish_tone(b_ing, 660)   # partner's tone
    b_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-B", name="Maple"))

    a_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
    await _collect_partner_only(a_out, "F1: caller cannot receive own reflected output (manual subscribe)")

    await a_out.disconnect()
    a_out2 = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
    await _collect_partner_only(a_out2, "F2: after reconnect, caller still hears only the partner")

    await wk.stop()
    wk2 = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk2.start()
    a_out3 = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
    await _collect_partner_only(a_out3, "F3: after worker restart (new output tracks), caller still hears only the partner")

    for s in (st1, st2):
        s.set()
    pm1.cancel(); pm2.cancel()
    for r in (a_ing, b_ing, b_out, a_out2, a_out3):
        try:
            await r.disconnect()
        except Exception:
            pass
    await wk2.stop()


# --------------------------------------------------------------------------
# G: lifecycle â€” repeated reconnects do not accumulate orphaned tracks or audio
# --------------------------------------------------------------------------
async def test_g_reconnect_no_track_accumulation(env: Env):
    """Reconnecting a caller multiple times must not leave orphaned output tracks in the
    playout room and must not cause the receiving caller to hear duplicated audio."""
    base = f"G-{int(time.time() * 1000)}"
    ingest, playout = base, base + "-out"
    wk = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk.start()

    a_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-A", name="Cedar"))
    b_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-B", name="Maple"))
    _, _, stA, pmA = await publish_tone(a_ing, 440)
    _, _, stB, pmB = await publish_tone(b_ing, 660)

    # B joins playout to receive A's tone; will verify no duplicate
    b_recv = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-B", name="Maple"))
    cb = FrameCollector(); cb.attach(b_recv)

    # A reconnects to playout three times in sequence
    for _ in range(3):
        a_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-A", name="Cedar"))
        await asyncio.sleep(0.8)
        await a_out.disconnect()
        await asyncio.sleep(0.4)

    await asyncio.sleep(3.0)  # let any trailing audio settle

    # Check 1: the worker should have at most 1 live publication per caller identity
    worker_in_playout = b_recv.remote_participants.get("relay")
    pub_count = 0
    if worker_in_playout:
        pub_count = sum(1 for p in worker_in_playout.track_publications.values()
                        if p.kind == rtc.TrackKind.KIND_AUDIO)

    # Check 2: B received audio, but dominant freq is 440 Hz (A's tone), not doubled
    freq_b, rms_b = dominant_freq(bytes(cb.pcm), cb.sample_rate)
    audio_ok = rms_b > 500 and abs(freq_b - 440) < 25

    # Check 3: worker's internal outputs dict has exactly one entry per identity
    worker_output_count = len(wk.outputs)

    cond = pub_count <= 2 and audio_ok and worker_output_count <= 2
    check("G: repeated reconnects do not accumulate orphaned tracks or duplicate audio", cond,
          f"pub_count={pub_count} worker_outputs={worker_output_count} A_freq_to_B={freq_b:.0f}Hz rms={rms_b:.0f}")

    stA.set(); stB.set(); pmA.cancel(); pmB.cancel()
    await cb.close()
    for r in (a_ing, b_ing, b_recv):
        try:
            await r.disconnect()
        except Exception:
            pass
    await wk.stop()


async def test_h_worker_starts_after_callers(env: Env):
    """Callers already publishing when the worker starts (e.g. worker restart) must get
    exactly one source reader each: no duplicate processing, usage, or audio."""
    base = f"H-{int(time.time() * 1000)}"
    ingest, playout = base, base + "-out"
    a_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-A", name="Cedar"))
    b_ing = await connect(env.url, tokens.caller_ingest_token(env.key, env.secret, room=ingest, identity="caller-B", name="Maple"))
    _s1, _p1, st1, pm1 = await publish_tone(a_ing, 440)
    _s2, _p2, st2, pm2 = await publish_tone(b_ing, 660)
    b_out = await connect(env.url, tokens.caller_playout_token(env.key, env.secret, room=playout, identity="caller-B", name="Maple"))
    await asyncio.sleep(1.0)
    wk = BridgeWorker(env.url, env.key, env.secret, ingest, playout, holdback_ms=0, auto_commit=True)
    await wk.start()
    await asyncio.sleep(3.0)
    starts = dict(wk.reader_starts)
    cond = starts.get("caller-A") == 1 and starts.get("caller-B") == 1
    check("H: worker starting after callers creates exactly one reader per caller", cond, f"reader_starts={starts}")
    for s in (st1, st2):
        s.set()
    pm1.cancel(); pm2.cancel()
    for r in (a_ing, b_ing, b_out):
        try:
            await r.disconnect()
        except Exception:
            pass
    await wk.stop()


async def main():
    # Test-mode flags from a reused shell must not change what these tests exercise.
    for k in ("REMOTE_TONE_TEST", "LIVEKIT_LOCAL_TEST_RELAY", "DEEPGRAM_URL", "DEEPGRAM_API_KEY",
              "STT_SPENDING_CAP_USD", "USAGE_STATE_FILE"):
        os.environ.pop(k, None)
    env = Env()
    print(f"LiveKit: {env.url}")
    for t in (test_a_ingest_isolation, test_b_playout_publish_blocked, test_c_passthrough,
              test_d_failure_hold, test_e_identifiable_audio, test_f_own_output_denied,
              test_g_reconnect_no_track_accumulation, test_h_worker_starts_after_callers):
        print(f"\n=== {t.__name__} ===")
        try:
            await t(env)
        except Exception as e:  # noqa: BLE001
            check(t.__name__, False, f"ERROR {e!r}")
            import traceback
            traceback.print_exc()
        await asyncio.sleep(0.5)

    print("\n=== summary ===")
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    for name, ok, detail in RESULTS:
        print(("PASS" if ok else "FAIL"), name, ("[" + detail + "]") if detail and not ok else "")
    print(f"\n{passed}/{len(RESULTS)} passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

