"""Two-room relay worker (Phase 2 hardened: fail-closed redaction + orphan-track cleanup).

FAIL-CLOSED POLICY
  Missing, disabled, or failed STT → output is held. The worker never silently
  selects an unredacted relay mode. The only exception is LIVEKIT_LOCAL_TEST_RELAY=1
  (an explicit local-test flag), which enables auto-commit (watermark tracks input,
  no redaction). That flag must be set consciously; it is never the default.

  Deepgram is DISABLED until both DEEPGRAM_API_KEY and STT_SPENDING_CAP_USD > 0 are
  supplied. With Deepgram disabled and LIVEKIT_LOCAL_TEST_RELAY unset, STT defaults to
  hold-mode: audio accumulates until the max-hold watermark is exceeded, then the
  backlog is discarded and the worker resumes from a fresh boundary. No unredacted audio
  is ever released. The UI shows "RELAY TEST — audio is unredacted" when the local-test
  flag is set.

ORPHAN-TRACK CLEANUP
  Each caller identity maps to exactly one live output track. On reconnect (same identity
  rejoining playout) or worker restart, the old track is unpublished and its resources
  released before a new one is created. Reader tasks are cancelled when their stream ends.

TWO-ROOM ISOLATION
  Callers hold two LiveKit connections:
    ingest  – canPublish=true, canSubscribe=false  (source mic, cannot reach partner's raw track)
    playout – canSubscribe=true, canPublish=false  (receive only the worker's cleaned output)
  Isolation rests on token grants (JWT-signed), not on caller-controlled publisher permissions.
  See .kiro/specs/anonymous-call/design.md §3.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time
from collections import deque
from urllib.parse import urlparse

import numpy as np
from livekit import rtc

import tokens
import digit_shape
import email_shape
from detector import Detector
from redaction import RedactionPipeline
from stt import DeepgramSTT, STTResult

log = logging.getLogger("bridge")

SAMPLE_RATE = 48000
NUM_CHANNELS = 1


def _spending_cap_set() -> bool:
    cap = os.environ.get("STT_SPENDING_CAP_USD", "")
    try:
        return float(cap) > 0
    except ValueError:
        return False


def _resolve_stt_mode() -> tuple[bool, str]:
    """Return (auto_commit, mode_label). Fail-closed: auto_commit is False unless
    LIVEKIT_LOCAL_TEST_RELAY=1 is explicitly set.

    Returns:
        auto_commit: True only when LIVEKIT_LOCAL_TEST_RELAY=1
        mode_label:  human-readable description for logging / UI
    """
    if os.environ.get("LIVEKIT_LOCAL_TEST_RELAY", "").strip() == "1":
        return True, "LOCAL_TEST_RELAY (unredacted, auto-commit watermark)"

    deepgram = DeepgramSTT.from_env()
    if deepgram is not None:
        return False, f"DEEPGRAM (live; {deepgram.limiter.report()})"

    return False, "HOLD (no STT configured — audio held until max_hold, then discarded)"


def _dbfs(sum_sq: float, n: int) -> float:
    if n <= 0 or sum_sq <= 0:
        return -120.0
    return 20 * math.log10(math.sqrt(sum_sq / n) / 32768.0)


class _ReaderStats:
    """Content-free per-caller counters: frame counts, audio levels, result/word COUNTS.
    No transcript text, timestamps, or audio samples are stored or logged."""

    def __init__(self) -> None:
        self.frames_in = 0
        self.frames_released = 0
        self.frames_undelivered = 0  # released while no listener output existed
        self.deliveries = 0
        self.finals = 0
        self.interims = 0
        self.words = 0
        self.eos = 0
        self.discards = 0
        self.unchecked_s = 0.0
        self._in_sq = 0.0
        self._in_n = 0
        self._rel_sq = 0.0
        self._rel_n = 0
        self._masked_seen = 0
        self._last_log = time.monotonic()
        # Worker hold delay: arrival time of each input frame, keyed by its sample index,
        # matched when that audio is released. Times only; no audio or word timing.
        self._arrivals: deque[tuple[int, float]] = deque(maxlen=6000)  # ~60 s of 10 ms frames
        self._delay_sum = 0.0
        self._delay_n = 0
        self._delay_max = 0.0
        self.delay_max_overall = 0.0

    @staticmethod
    def _sq(pcm: bytes) -> tuple[float, int]:
        a = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
        return float(np.dot(a, a)), a.size

    def add_in(self, pcm: bytes) -> None:
        self.frames_in += 1
        s, n = self._sq(pcm)
        self._in_sq += s
        self._in_n += n

    def note_arrival(self, start_sample: int) -> None:
        self._arrivals.append((start_sample, time.monotonic()))

    def _note_release(self, start_sample: int) -> None:
        arrived = None
        while self._arrivals and self._arrivals[0][0] <= start_sample:
            arrived = self._arrivals.popleft()[1]
        if arrived is None:
            return
        d = time.monotonic() - arrived
        self._delay_sum += d
        self._delay_n += 1
        self._delay_max = max(self._delay_max, d)
        self.delay_max_overall = max(self.delay_max_overall, d)

    def add_released(self, pcm: bytes, delivered: int, start_sample: int | None = None) -> None:
        if start_sample is not None:
            self._note_release(start_sample)
        self.frames_released += 1
        self.deliveries += delivered
        if delivered == 0:
            self.frames_undelivered += 1
        s, n = self._sq(pcm)
        self._rel_sq += s
        self._rel_n += n

    def add_result(self, r: STTResult) -> None:
        if r.is_end_of_speech:
            self.eos += 1
        elif r.committed:
            self.finals += 1
            self.words += len(r.words)
        else:
            self.interims += 1

    def maybe_log(self, tag: str, flags: int, provisional: int, masked_total: int = 0,
                  force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_log < 5.0:
            return
        self._last_log = now
        masked = max(0, masked_total - self._masked_seen)
        self._masked_seen = masked_total
        masked_pct = 100.0 * masked / self._rel_n if self._rel_n else 0.0
        # Where speech stops, in order: in (mic reached worker) -> released (passed the
        # checked boundary) -> masked share -> to_listener (captured into a listener output).
        log.info(
            "stats [%s]: in=%d frames (%.1f dBFS) released=%d (%.1f dBFS, masked %.0f%%) "
            "to_listener=%d undelivered=%d | stt finals=%d words=%d interim=%d eos=%d | "
            "flags=%d provisional=%d discards=%d max_unchecked=%.1fs | "
            "hold_delay avg=%s max=%s (worker only; excludes network and playout)",
            tag, self.frames_in, _dbfs(self._in_sq, self._in_n), self.frames_released,
            _dbfs(self._rel_sq, self._rel_n), masked_pct, self.deliveries, self.frames_undelivered,
            self.finals, self.words, self.interims, self.eos, flags, provisional,
            self.discards, self.unchecked_s,
            f"{self._delay_sum / self._delay_n:.2f}s" if self._delay_n else "n/a",
            f"{self._delay_max:.2f}s" if self._delay_n else "n/a",
        )
        self._in_sq = self._in_n = 0
        self._rel_sq = self._rel_n = 0
        self.unchecked_s = 0.0
        self._delay_sum = 0.0
        self._delay_n = 0
        self._delay_max = 0.0


class _Output:
    """One cleaned output track in the playout room, addressed to a single caller.

    Keeps a reference to its reader task so the task can be cancelled on cleanup.
    """
    __slots__ = ("identity", "source", "track", "pub", "reader_task")

    def __init__(self, identity: str, source: rtc.AudioSource):
        self.identity = identity
        self.source: rtc.AudioSource = source
        self.track: rtc.LocalAudioTrack | None = None
        self.pub: rtc.LocalTrackPublication | None = None
        self.reader_task: asyncio.Task | None = None  # ingest reader associated with this output


class BridgeWorker:
    def __init__(
        self,
        url: str,
        api_key: str,
        api_secret: str,
        ingest_room: str,
        playout_room: str,
        *,
        max_hold_ms: int = 4000,
        holdback_ms: int | None = None,
        pad_ms: int = 150,
        auto_commit: bool | None = None,  # None → use _resolve_stt_mode(); True/False → override (tests)
    ):
        self.url = url
        self.api_key = api_key
        self.api_secret = api_secret
        self.ingest_room = ingest_room
        self.playout_room = playout_room
        self.max_hold_ms = max_hold_ms
        self.holdback_ms = int(os.environ.get("HOLDBACK_MS", holdback_ms if holdback_ms is not None else 2500))
        self.pad_ms = pad_ms
        # When unchecked audio exceeds this, ask the provider to finalize (bounded delay).
        self.finalize_after_ms = int(os.environ.get("FINALIZE_AFTER_MS", "1500"))
        # Opt-in digit-pattern diagnostic: group lengths, timing, order only (digit_shape.py).
        self.digit_shape_log = os.environ.get("DIGIT_SHAPE_LOG") == "1"
        if self.digit_shape_log:
            log.info("digit-pattern diagnostic ON (group lengths, timing, order only)")
        # Opt-in email-format diagnostic: format markers, timing, order only (email_shape.py).
        self.email_shape_log = os.environ.get("EMAIL_SHAPE_LOG") == "1"
        if self.email_shape_log:
            log.info("email-format diagnostic ON (format markers, timing, order only)")

        # REMOTE_TONE_TEST=1: outputs carry a generated tone; caller audio is never read or
        # relayed and no STT is opened. Verifies LiveKit -> browser -> headphones playback.
        # Only an env-configured worker (auto_commit=None) honours the tone flag; a worker
        # built with an explicit auto_commit (tests) never silently switches to tone mode.
        self.tone_test = auto_commit is None and os.environ.get("REMOTE_TONE_TEST", "").strip() == "1"
        if self.tone_test:
            self.auto_commit, mode_label = False, "REMOTE TONE TEST (no caller audio relayed; no STT)"
        elif auto_commit is None:
            self.auto_commit, mode_label = _resolve_stt_mode()
        else:
            self.auto_commit = auto_commit
            mode_label = f"OVERRIDE auto_commit={auto_commit}"
        # A local mock STT recognizes no words, so released audio is effectively unredacted.
        dg_host = urlparse(os.environ.get("DEEPGRAM_URL", "")).hostname or ""
        self.mock_stt = dg_host in ("127.0.0.1", "localhost", "::1")
        self.unredacted = bool(self.auto_commit or (self.mock_stt and not self.tone_test))
        if self.mock_stt and not self.tone_test:
            mode_label = (f"MOCK STT at {dg_host} (local, no recognition): audio effectively "
                          "UNREDACTED; callers see the red banner")
        log.info("STT mode: %s", mode_label)
        self.mode_label = mode_label

        self.ingest: rtc.Room | None = None
        self.playout: rtc.Room | None = None

        # playout identity → _Output; exactly one live output track per caller
        self.outputs: dict[str, _Output] = {}
        # ingest identity → AudioStream (replaced on reconnect / track replacement)
        self.input_streams: dict[str, tuple[str, rtc.AudioStream]] = {}  # identity -> (track sid, stream)
        # background tasks (readers + ensure_output tasks)
        self.tasks: set[asyncio.Task] = set()
        self._stopped = False
        self._capture_warned: dict[str, float] = {}
        self.reader_starts: dict[str, int] = {}  # diagnostics: source readers started per caller
        self.reader_stats: dict[str, _ReaderStats] = {}

    # ----- lifecycle -------------------------------------------------------

    async def start(self) -> None:
        self.ingest = rtc.Room()
        self.playout = rtc.Room()

        self.playout.on("participant_connected", self._on_playout_connected)
        self.playout.on("participant_disconnected", self._on_playout_disconnected)
        self.ingest.on("track_subscribed", self._on_ingest_track)
        self.ingest.on("track_unsubscribed", self._on_ingest_track_gone)
        self.ingest.on("participant_disconnected", self._on_ingest_participant_gone)

        await self.ingest.connect(
            self.url,
            tokens.worker_ingest_token(self.api_key, self.api_secret, room=self.ingest_room),
            rtc.RoomOptions(auto_subscribe=True),
        )
        await self.playout.connect(
            self.url,
            tokens.worker_playout_token(self.api_key, self.api_secret, room=self.playout_room),
            rtc.RoomOptions(auto_subscribe=False),
        )
        log.info("worker connected: ingest=%s playout=%s", self.ingest_room, self.playout_room)

        # Operator liveness heartbeat: callers treat the operator as present only while
        # these arrive, so a crashed worker isn't mistaken for a live one.
        hb = asyncio.create_task(self._heartbeat())
        self.tasks.add(hb)
        hb.add_done_callback(self.tasks.discard)
        if self.tone_test:
            tt = asyncio.create_task(self._tone_loop())
            self.tasks.add(tt)
            tt.add_done_callback(self.tasks.discard)

        # handle participants that were already present before the worker connected
        for p in self.playout.remote_participants.values():
            await self._ensure_output(p)
        for p in self.ingest.remote_participants.values():
            for pub in p.track_publications.values():
                if pub.track is not None:
                    self._on_ingest_track(pub.track, pub, p)

    async def stop(self) -> None:
        self._stopped = True
        for t in list(self.tasks):
            t.cancel()
        await asyncio.gather(*list(self.tasks), return_exceptions=True)
        for _sid, stream in self.input_streams.values():
            try:
                await stream.aclose()
            except Exception:
                pass
        self.input_streams.clear()
        if self.ingest:
            try:
                await self.ingest.disconnect()
            except Exception:
                pass
        if self.playout:
            try:
                await self.playout.disconnect()
            except Exception:
                pass
        self.outputs.clear()
        log.info("worker stopped")

    async def _tone_loop(self) -> None:
        """Tone-test mode: a steady 440 Hz tone into every output, paced to real time."""
        n = SAMPLE_RATE // 100
        phase = 0
        t_next = time.monotonic()
        last_log = 0.0
        frames = 0
        while not self._stopped:
            idx = np.arange(phase, phase + n)
            pcm = (np.sin(2 * np.pi * 440 * idx / SAMPLE_RATE) * 6000).astype("<i2").tobytes()
            phase += n
            frame = rtc.AudioFrame(pcm, SAMPLE_RATE, NUM_CHANNELS, n)
            for out in list(self.outputs.values()):
                try:
                    await out.source.capture_frame(frame)
                except Exception:
                    pass
            frames += 1
            now = time.monotonic()
            if now - last_log >= 5.0:
                last_log = now
                log.info("tone test: %d frames sent to %d output(s) at -14.7 dBFS", frames, len(self.outputs))
            t_next += 0.01
            await asyncio.sleep(max(0.0, t_next - time.monotonic()))

    async def _heartbeat(self) -> None:
        # The heartbeat also tells callers when audio is effectively unredacted (explicit
        # relay mode, or a local mock STT that recognizes nothing), so the page shows the red
        # banner. It carries a flag only, never audio or transcript content.
        payload = json.dumps({"t": "hb", "unredacted": self.unredacted}).encode()
        while not self._stopped:
            try:
                await self.playout.local_participant.publish_data(payload, reliable=True, topic="operator")
            except Exception:
                pass
            await asyncio.sleep(1.0)

    # ----- playout: one output track per caller, orphan cleanup on reconnect --

    def _on_playout_connected(self, participant) -> None:
        t = asyncio.create_task(self._ensure_output(participant))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    def _on_playout_disconnected(self, participant) -> None:
        out = self.outputs.pop(participant.identity, None)
        if out is not None:
            # schedule unpublish so the track is cleanly removed
            t = asyncio.create_task(self._unpublish_output(out))
            self.tasks.add(t)
            t.add_done_callback(self.tasks.discard)
            log.info("playout caller left: %s", participant.identity)
        self._apply_permissions()

    async def _unpublish_output(self, out: _Output) -> None:
        """Unpublish an output track and release its resources."""
        if out.pub is not None and self.playout is not None:
            try:
                await self.playout.local_participant.unpublish_track(out.pub.sid)
            except Exception as e:
                log.debug("unpublish_track error (non-fatal): %s", e)
        out.pub = None
        out.track = None

    async def _ensure_output(self, participant) -> None:
        """Publish a cleaned output track for this participant.

        If a track already exists for this identity (caller reconnected or worker
        restarted), unpublish the old one first so no orphaned tracks accumulate.
        """
        identity = participant.identity
        if identity == "relay":
            return

        # Unpublish any existing output for this identity (handles reconnect)
        old = self.outputs.pop(identity, None)
        if old is not None:
            log.info("replacing existing output for %s (reconnect / worker restart)", identity)
            await self._unpublish_output(old)

        source = rtc.AudioSource(SAMPLE_RATE, NUM_CHANNELS, queue_size_ms=self.max_hold_ms)
        track = rtc.LocalAudioTrack.create_audio_track(f"out-{identity}", source)
        pub = await self.playout.local_participant.publish_track(
            track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        )
        out = _Output(identity, source)
        out.track = track
        out.pub = pub
        self.outputs[identity] = out
        self._apply_permissions()
        log.info("published cleaned output for %s (sid=%s)", identity, pub.sid)

    def _apply_permissions(self) -> None:
        """Worker-side: restrict each caller to subscribe only to their own output track."""
        perms = [
            rtc.ParticipantTrackPermission(
                participant_identity=identity,
                allow_all=False,
                allowed_track_sids=[out.pub.sid],
            )
            for identity, out in self.outputs.items()
            if out.pub is not None
        ]
        try:
            self.playout.local_participant.set_track_subscription_permissions(
                allow_all_participants=False, participant_permissions=perms
            )
        except Exception as e:
            log.warning("set_track_subscription_permissions failed: %s", e)

    # ----- ingest: read each source mic and route to the partner's output --

    def _on_ingest_track(self, track, publication, participant) -> None:
        identity = participant.identity
        if identity == "relay":
            return
        current = self.input_streams.get(identity)
        if current is not None and current[0] == track.sid:
            return  # already reading this exact track (event + startup scan): one reader only
        if current is not None:
            asyncio.create_task(current[1].aclose())  # track replaced: retire the old reader
        stream = rtc.AudioStream(track)
        self.input_streams[identity] = (track.sid, stream)
        self.reader_starts[identity] = self.reader_starts.get(identity, 0) + 1
        t = asyncio.create_task(self._reader(identity, stream))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        log.info("subscribed source mic for %s (sid=%s)", identity, track.sid)

    def _close_input(self, identity: str, sid: str | None = None) -> None:
        current = self.input_streams.get(identity)
        if current is None or (sid is not None and current[0] != sid):
            return
        self.input_streams.pop(identity, None)
        asyncio.create_task(current[1].aclose())

    def _on_ingest_track_gone(self, track, publication, participant) -> None:
        self._close_input(participant.identity, getattr(track, "sid", None))

    def _on_ingest_participant_gone(self, participant) -> None:
        self._close_input(participant.identity)
        log.info("ingest caller left: %s", participant.identity)

    async def _reader(self, src_identity: str, stream: rtc.AudioStream) -> None:
        """Relay one source track through the redaction pipeline.

        FAIL-CLOSED: if auto_commit is False (the default) and no STT is feeding
        push_result(), the watermark never advances past the input, depth eventually
        exceeds max_hold, and check_failure() discards the backlog — audio is held,
        not released unredacted.

        RELEASE BOUNDARY: every provider final result (including silent ones) carries
        its processed interval; detection runs first, then the checked boundary
        advances. speech_final bounds release to that utterance's processed end only;
        later buffered audio stays held. If the unchecked span exceeds
        FINALIZE_AFTER_MS, a Finalize is sent so the boundary keeps moving. On track
        end, CloseStream flushes the provider and only confirmed audio is released.

        LATENCY NOTE: total one-way delay ≈ WebRTC transport + STT finalization time
        + holdback. The holdback (default 2500 ms) is added *after* STT commits its
        result. It is a late-revision absorption margin, not the total delay. With
        Deepgram Nova-3 at ~300 ms finalization the lower-bound (best case) is roughly
        300 + 2500 = 2800 ms one-way. This is measured, not assumed; see Phase 4.

        PAUSE-BETWEEN-CHUNKS LIMITATION: see stt.py module docstring.
        """
        pipe = RedactionPipeline(
            SAMPLE_RATE,
            holdback_ms=self.holdback_ms,
            max_hold_ms=self.max_hold_ms,
            pad_ms=self.pad_ms,
            detector=Detector(),
            auto_commit=self.auto_commit,
        )
        tag = src_identity[:12]
        if self.tone_test:
            log.info("tone test: not reading or relaying audio from %s", tag)
            return
        stats = _ReaderStats()
        self.reader_stats[src_identity] = stats
        finalize_after = int(self.finalize_after_ms * SAMPLE_RATE / 1000)
        dg: DeepgramSTT | None = None
        drain_task: asyncio.Task | None = None
        last_start_attempt = 0.0
        stt_refused_logged = False
        last_frame = None

        async def start_stt() -> None:
            nonlocal dg, drain_task, last_start_attempt, stt_refused_logged
            if self.auto_commit or self._stopped:
                return
            last_start_attempt = time.monotonic()
            cand = DeepgramSTT.from_env()
            if cand is None:
                return  # no STT configured: HOLD (fail-closed)
            try:
                await cand.start()
            except Exception as e:
                if not stt_refused_logged:
                    log.error("STT start failed for %s (%s) - holding audio", tag, e)
                    stt_refused_logged = True
                return
            stt_refused_logged = False
            dg = cand
            drain_task = asyncio.create_task(self._drain_stt(cand, pipe, tag, stats))
            self.tasks.add(drain_task)
            drain_task.add_done_callback(self.tasks.discard)

        async def stop_stt(graceful: bool) -> None:
            nonlocal dg, drain_task
            cur, task = dg, drain_task
            dg, drain_task = None, None
            if cur is not None and graceful:
                try:
                    await cur.finish()  # CloseStream: provider flushes and finalizes
                except Exception:
                    pass
            if task is not None:
                if graceful:
                    try:
                        await asyncio.wait_for(asyncio.shield(task), timeout=1.0)
                    except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                        pass
                task.cancel()
            if cur is not None:
                await cur.stop()

        await start_stt()
        try:
            async for ev in stream:
                frame = ev.frame
                last_frame = frame
                pcm = bytes(frame.data)
                stats.add_in(pcm)
                stats.note_arrival(pipe.cursor)
                pipe.push_frame(pcm)
                if dg is not None:
                    if not await dg.push_audio(pcm):
                        # failed or budget/test window exhausted: stop the active stream;
                        # the pipeline holds until the next fresh boundary.
                        await stop_stt(graceful=False)
                    elif pipe.buffered_depth > finalize_after:
                        await dg.finalize()  # keep the checked boundary moving
                stats.unchecked_s = max(stats.unchecked_s, pipe.buffered_depth / SAMPLE_RATE)
                if pipe.check_failure() == "hold":
                    stats.discards += 1
                    log.warning("HOLD/DISCARD: %s backlog exceeded max_hold; fresh boundary", tag)
                    # Fresh boundary: restart STT so provider timestamps restart at 0.
                    await stop_stt(graceful=False)
                    if time.monotonic() - last_start_attempt >= 2.0:
                        await start_stt()
                    continue
                if dg is None and not self.auto_commit and time.monotonic() - last_start_attempt >= 5.0:
                    await start_stt()  # bounded retry; pipeline holds meanwhile
                await self._release(pipe.drain(), frame, src_identity, stats)
                self._log_events(pipe, tag)
                stats.maybe_log(tag, len(pipe._flags), pipe.provisional_count, pipe.masked_samples)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("reader stopped for %s (%s) - output held", tag, type(e).__name__)
        finally:
            # Caller's track ended: flush STT so the last checked words can release.
            # Only provider-confirmed audio is released; unchecked audio is dropped.
            await stop_stt(graceful=True)
            if last_frame is not None:
                try:
                    await self._release(pipe.drain(), last_frame, src_identity, stats)
                except Exception:
                    pass
            self._log_events(pipe, tag)
            stats.maybe_log(tag, len(pipe._flags), pipe.provisional_count, pipe.masked_samples, force=True)

    async def _release(self, frames, template, src_identity: str, stats: "_ReaderStats | None" = None) -> None:
        for _start, cleaned in frames:
            out_frame = rtc.AudioFrame(cleaned, template.sample_rate, template.num_channels, len(cleaned) // 2)
            delivered = 0
            for oid, out in list(self.outputs.items()):
                if oid == src_identity:
                    continue  # never route audio back to its own speaker
                try:
                    await out.source.capture_frame(out_frame)
                    delivered += 1
                except Exception as e:
                    now = time.monotonic()
                    if now - self._capture_warned.get(oid, 0.0) > 5.0:
                        self._capture_warned[oid] = now
                        log.warning("capture_frame failed for %s: %s", oid[:12], str(e)[:160])
            if stats is not None:
                stats.add_released(cleaned, delivered, _start)

    @staticmethod
    def _log_events(pipe: RedactionPipeline, tag: str) -> None:
        if pipe.events:
            for ev_str in pipe.events:
                # Events contain only span kind (e.g. "leak:phone"), never text or timestamps
                log.info("pipeline event [%s]: %s", tag, ev_str)
            pipe.events.clear()

    async def _drain_stt(
        self, dg: DeepgramSTT, pipe: RedactionPipeline, src_identity: str, stats: "_ReaderStats | None" = None
    ) -> None:
        """Continuously receive STT results and feed them to the pipeline."""
        tag = src_identity[:12]
        seq = 0                 # order of final results on this stream
        eos_pending = False     # log the end-of-speech that follows a numeric final
        try:
            async for result in dg.results():
                if stats is not None:
                    stats.add_result(result)
                if self.digit_shape_log or self.email_shape_log:
                    if result.is_end_of_speech:
                        if eos_pending:
                            log.info("format [%s] #%d eos t=%.1fs", tag, seq, result.eos_end_time)
                            eos_pending = False
                    elif result.committed:
                        seq += 1   # one order counter shared by both diagnostics
                        if self.digit_shape_log:
                            shp = digit_shape.shape(result.words)
                            if shp is not None:
                                a, b = digit_shape.numeric_span(result.words)
                                # group lengths, timing, order only (author-authorized)
                                log.info("digits [%s] #%d t=%.1f-%.1fs shape=%s", tag, seq, a, b, shp)
                                eos_pending = True
                        if self.email_shape_log:
                            em = email_shape.shape(result.words)
                            if em is not None:
                                a, b = email_shape.marker_span(result.words)
                                # format markers, timing, order only (author-authorized)
                                log.info("email-format [%s] #%d t=%.1f-%.1fs shape=%s", tag, seq, a, b, em)
                                eos_pending = True
                pipe.push_result(result)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("STT drain error for %s: %s", src_identity, e)
