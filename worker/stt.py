"""Swappable streaming STT interface + Deepgram live adapter + shared usage limiter.

WHY A DIRECT WEBSOCKET CLIENT (not livekit-plugins-deepgram):
  1. The plugin's stream() requires livekit.agents' http_context, which only exists
     inside an agent job. This bridge runs outside the agent job runner, so the plugin
     raised "outside of a job context" and every caller fell back to HOLD.
  2. The plugin drops empty final results and emits END_OF_SPEECH without a time.
     Release must be bounded by the provider-confirmed processed interval
     (Results.start + Results.duration), including silent intervals, so this client
     forwards every final result with that interval.

DEEPGRAM SETTINGS SENT ON EVERY CONNECTION (see query_params):
  model=nova-3, encoding=linear16, sample_rate, channels=1, interim_results=true,
  numerals=true, endpointing, punctuate=false, smart_format=false,
  mip_opt_out=true  (no retention / model-improvement use; usage metadata only).

USAGE BUDGET (UsageLimiter, one shared instance per worker process):
  - Counts seconds of audio actually sent to Deepgram (the billed quantity), across
    both callers, reconnects, and retries.
  - Persisted to USAGE_STATE_FILE (atomic write at least once per second of audio),
    so usage survives worker restarts. A hard crash can lose at most ~1 s of counted audio.
  - Estimate uses the conservative regular rate ($0.0077/min). It is a LOCAL estimate;
    Deepgram has no documented hard project spend cap (prepaid credit exhaustion is the
    only provider-side stop).
  - Exhaustion stops ACTIVE streams: push_audio() closes the stream instead of sending.

WALL-CLOCK TEST LIMIT:
  WALL_CLOCK_LIMIT_S (default 300) starts when the FIRST Deepgram stream starts, not at
  worker boot, and the start time is persisted with the usage state. Once elapsed, all
  streams stop and new ones are refused.

AUTHORIZED ADDITIONAL WINDOWS (STT_TEST_WINDOW):
  Without STT_TEST_WINDOW, the original window (session_started_at) applies, as before.
  With STT_TEST_WINDOW=<id>, that named window applies instead. It also starts at the
  first stream and is persisted under "windows". A used id can never be reopened; a new
  test needs a new id, which is set only when the author authorizes it. total_minutes is
  never reset: every window counts against the same cumulative cap, and the original
  session_started_at is kept unchanged.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import AsyncIterator, Optional, Protocol
from urllib.parse import urlencode

log = logging.getLogger("stt")

DEFAULT_DEEPGRAM_URL = "wss://api.deepgram.com/v1/listen"
CONSERVATIVE_RATE_PER_MIN = 0.0077  # Nova-3 streaming regular rate (promo is $0.0048)


# ---------------------------------------------------------------------------
# Core types shared by every STT backend
# ---------------------------------------------------------------------------

@dataclass
class Word:
    text: str
    start: float   # seconds from stream origin
    end: float
    final: bool = True   # False -> interim hypothesis (may be revised)


@dataclass
class STTResult:
    words: list[Word]
    is_end_of_speech: bool = False
    eos_end_time: float = 0.0               # provider-confirmed end of the utterance (s)
    final: Optional[bool] = None            # explicit provider is_final flag
    processed_end: Optional[float] = None   # provider-confirmed processed interval end (s)

    @property
    def committed(self) -> bool:
        """Final results (including empty, silent ones) advance the release watermark."""
        if self.final is not None:
            return self.final
        return bool(self.words) and all(w.final for w in self.words)


class STT(Protocol):
    async def start(self) -> None: ...
    async def push_audio(self, pcm: bytes) -> bool: ...
    def results(self) -> AsyncIterator[STTResult]: ...
    async def finalize(self) -> None: ...
    async def finish(self) -> None: ...
    async def stop(self) -> None: ...


# ---------------------------------------------------------------------------
# Shared, persistent usage limiter
# ---------------------------------------------------------------------------

class UsageLimiter:
    def __init__(
        self,
        cap_usd: float,
        rate_per_minute: float = CONSERVATIVE_RATE_PER_MIN,
        state_file: str | None = None,
        wall_clock_limit_s: float | None = None,
        window_id: str | None = None,
    ):
        self._cap_usd = cap_usd
        self._rate = rate_per_minute
        self._state_file = state_file or os.environ.get(
            "USAGE_STATE_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".usage_state.json")
        )
        self._wall_clock_limit_s = (
            wall_clock_limit_s
            if wall_clock_limit_s is not None
            else float(os.environ.get("WALL_CLOCK_LIMIT_S", "300") or 300)
        )
        self._lock = threading.Lock()
        self._minutes = 0.0
        self._session_started_at: float | None = None  # original window, persisted
        self._windows: dict[str, float] = {}            # authorized extra windows: id -> start
        self._window_id: str | None = (window_id if window_id is not None
                                       else os.environ.get("STT_TEST_WINDOW") or None)
        self._unsaved_s = 0.0
        self._load_state()

    # -- persistence --------------------------------------------------------
    def _load_state(self) -> None:
        try:
            if os.path.exists(self._state_file):
                with open(self._state_file, encoding="utf-8") as f:
                    data = json.load(f)
                self._minutes = float(data.get("total_minutes", 0.0))
                started = data.get("session_started_at")
                self._session_started_at = float(started) if started else None
                self._windows = {str(k): float(v) for k, v in (data.get("windows") or {}).items()}
                log.info("UsageLimiter: loaded %.3f min (window %s started: %s)",
                         self._minutes, self._window_id or "original",
                         "yes" if self._active_start() else "no")
        except Exception as e:  # corrupt state must not silently reset to zero spend
            log.error("UsageLimiter: state file unreadable (%s); refusing STT", type(e).__name__)
            self._minutes = float("inf")

    def _save_state(self) -> None:
        try:
            d = os.path.dirname(self._state_file)
            if d:
                os.makedirs(d, exist_ok=True)
            tmp = self._state_file + ".tmp"
            state = {"total_minutes": self._minutes,
                     "session_started_at": self._session_started_at}
            if self._windows:
                state["windows"] = self._windows
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(state, f)
            os.replace(tmp, self._state_file)
        except Exception as e:
            log.warning("UsageLimiter: could not save state (%s)", type(e).__name__)

    # -- budget ---------------------------------------------------------------
    @property
    def cap_minutes(self) -> float:
        return self._cap_usd / self._rate

    @property
    def minutes_used(self) -> float:
        with self._lock:
            return self._minutes

    def _active_start(self) -> float | None:
        """Start time of the window that applies to this process (caller holds the lock)."""
        if self._window_id is None:
            return self._session_started_at
        return self._windows.get(self._window_id)

    def start_session(self) -> None:
        """Start the active wall-clock test window on the first STT stream (persisted)."""
        with self._lock:
            if self._active_start() is None:
                now = time.time()
                if self._window_id is None:
                    self._session_started_at = now
                else:
                    self._windows[self._window_id] = now
                self._save_state()
                log.info("UsageLimiter: test window %s started (limit %.0fs)",
                         self._window_id or "original", self._wall_clock_limit_s)

    def session_elapsed_s(self) -> float:
        with self._lock:
            started = self._active_start()
            return 0.0 if started is None else time.time() - started

    def exhausted_reason(self) -> str | None:
        with self._lock:
            if self._minutes >= self.cap_minutes:
                return "usage budget exhausted"
            started = self._active_start()
            if started is not None and time.time() - started >= self._wall_clock_limit_s:
                return "wall-clock test limit reached"
            return None

    def allow_call(self) -> bool:
        return self.exhausted_reason() is None

    def record_seconds(self, seconds: float) -> None:
        with self._lock:
            self._minutes += seconds / 60.0
            self._unsaved_s += seconds
            if self._unsaved_s >= 1.0 or self._minutes >= self.cap_minutes:
                self._unsaved_s = 0.0
                self._save_state()

    def record(self, minutes: float) -> None:  # backwards-compatible helper
        self.record_seconds(minutes * 60.0)

    def flush(self) -> None:
        with self._lock:
            self._unsaved_s = 0.0
            self._save_state()

    def report(self) -> str:
        with self._lock:
            started = self._active_start()
            elapsed = 0.0 if started is None else time.time() - started
            return (f"{self._minutes:.3f}/{self.cap_minutes:.1f} min used "
                    f"(est. ${self._minutes * self._rate:.4f} of ${self._cap_usd:.2f} cap; "
                    f"test window {self._window_id or 'original'} "
                    f"{elapsed:.0f}/{self._wall_clock_limit_s:.0f}s)")


_LIMITER: UsageLimiter | None = None
_LIMITER_LOCK = threading.Lock()


def _env_cap_usd() -> float:
    try:
        return float(os.environ.get("STT_SPENDING_CAP_USD", "").strip() or 0)
    except ValueError:
        return 0.0


def get_limiter() -> UsageLimiter | None:
    """One limiter per worker process, shared by every caller stream."""
    global _LIMITER
    with _LIMITER_LOCK:
        if _LIMITER is None:
            cap = _env_cap_usd()
            if cap <= 0:
                return None
            _LIMITER = UsageLimiter(cap)
        return _LIMITER


# ---------------------------------------------------------------------------
# Deepgram streaming adapter (direct WebSocket via aiohttp)
# ---------------------------------------------------------------------------

class DeepgramSTT:
    def __init__(self, api_key: str, limiter: UsageLimiter, sample_rate: int = 48000, url: str | None = None):
        self._api_key = api_key
        self._limiter = limiter
        self._sr = sample_rate
        self._url = url or os.environ.get("DEEPGRAM_URL", DEFAULT_DEEPGRAM_URL)
        self._endpointing_ms = int(os.environ.get("DEEPGRAM_ENDPOINTING_MS", "300"))
        self._session = None
        self._ws = None
        self._queue: asyncio.Queue[STTResult | None] = asyncio.Queue()
        self._recv_task: asyncio.Task | None = None
        self._closing = False
        self._last_finalize = 0.0
        self.failed = False

    @property
    def limiter(self) -> UsageLimiter:
        return self._limiter

    @staticmethod
    def query_params(sample_rate: int, endpointing_ms: int) -> dict[str, str]:
        return {
            "model": "nova-3",
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": "1",
            "interim_results": "true",
            "numerals": "true",
            "punctuate": "false",
            "smart_format": "false",
            "endpointing": str(endpointing_ms),
            "mip_opt_out": "true",
        }

    @staticmethod
    def from_env() -> "DeepgramSTT | None":
        api_key = os.environ.get("DEEPGRAM_API_KEY", "").strip()
        if not api_key:
            return None
        limiter = get_limiter()
        if limiter is None:
            return None
        return DeepgramSTT(api_key, limiter, sample_rate=int(os.environ.get("BRIDGE_SAMPLE_RATE", "48000")))

    async def start(self) -> None:
        reason = self._limiter.exhausted_reason()
        if reason:
            raise RuntimeError(f"STT unavailable: {reason}")
        import aiohttp

        url = f"{self._url}?{urlencode(self.query_params(self._sr, self._endpointing_ms))}"
        self._session = aiohttp.ClientSession()
        try:
            self._ws = await asyncio.wait_for(
                self._session.ws_connect(url, headers={"Authorization": f"Token {self._api_key}"}),
                timeout=10,
            )
        except Exception as e:
            await self._session.close()
            self._session = None
            raise RuntimeError(f"Deepgram connect failed ({type(e).__name__})") from None
        self._limiter.start_session()
        self._recv_task = asyncio.create_task(self._recv_loop())
        log.info("DeepgramSTT: stream open (mip_opt_out=true, endpointing=%dms)", self._endpointing_ms)

    async def push_audio(self, pcm: bytes) -> bool:
        """Send audio; returns False when the stream is unusable (failed/exhausted)."""
        if self._ws is None or self._ws.closed or self.failed:
            return False
        if not self._limiter.allow_call():
            log.warning("DeepgramSTT: %s; closing active stream", self._limiter.exhausted_reason())
            await self.stop()
            return False
        try:
            await self._ws.send_bytes(pcm)
        except Exception as e:
            self.failed = True
            log.warning("DeepgramSTT: send failed (%s)", type(e).__name__)
            return False
        self._limiter.record_seconds(len(pcm) / 2 / self._sr)
        return True

    async def finalize(self) -> None:
        """Ask Deepgram to finalize buffered audio (bounded processing delay)."""
        now = time.monotonic()
        if self._ws is None or self._ws.closed or now - self._last_finalize < 1.0:
            return
        self._last_finalize = now
        try:
            await self._ws.send_str(json.dumps({"type": "Finalize"}))
        except Exception:
            self.failed = True

    async def finish(self) -> None:
        """End of input: CloseStream flushes remaining audio; wait briefly for results."""
        if self._ws is None or self._ws.closed:
            return
        self._closing = True
        try:
            await self._ws.send_str(json.dumps({"type": "CloseStream"}))
        except Exception:
            return
        if self._recv_task:
            try:
                await asyncio.wait_for(asyncio.shield(self._recv_task), timeout=3.0)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                pass

    async def stop(self) -> None:
        self._closing = True
        if self._ws is not None and not self._ws.closed:
            try:
                await self._ws.close()
            except Exception:
                pass
        if self._recv_task:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except (asyncio.CancelledError, Exception):
                pass
            self._recv_task = None
        if self._session is not None:
            try:
                await self._session.close()
            except Exception:
                pass
            self._session = None
        self._ws = None
        self._limiter.flush()

    def results(self) -> AsyncIterator[STTResult]:
        return _QueueIterator(self._queue)

    async def _recv_loop(self) -> None:
        import aiohttp

        try:
            async for msg in self._ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        self._handle(json.loads(msg.data))
                    except (ValueError, KeyError, TypeError):
                        log.warning("DeepgramSTT: malformed message ignored")
                elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED):
                    break
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("DeepgramSTT: receive error (%s)", type(e).__name__)
        finally:
            if not self._closing:
                self.failed = True  # unexpected close -> fail-closed (pipeline holds)
                log.warning("DeepgramSTT: stream closed unexpectedly; holding audio")
            self._queue.put_nowait(None)

    def _handle(self, data: dict) -> None:
        if data.get("type") != "Results":
            return
        start = float(data.get("start", 0.0))
        duration = float(data.get("duration", 0.0))
        is_final = bool(data.get("is_final"))
        speech_final = bool(data.get("speech_final"))
        alts = (data.get("channel") or {}).get("alternatives") or []
        raw_words = alts[0].get("words", []) if alts else []
        words = [
            Word(text=str(w.get("word", "")), start=float(w["start"]), end=float(w["end"]), final=is_final)
            for w in raw_words
            if "start" in w and "end" in w
        ]
        if is_final:
            # Final results (even empty/silent ones) carry the processed interval.
            self._queue.put_nowait(STTResult(words=words, final=True, processed_end=start + duration))
            if speech_final:
                self._queue.put_nowait(STTResult(words=[], is_end_of_speech=True, eos_end_time=start + duration))
        elif words:
            self._queue.put_nowait(STTResult(words=words, final=False))


class _QueueIterator:
    def __init__(self, q: asyncio.Queue):
        self._q = q

    def __aiter__(self):
        return self

    async def __anext__(self) -> STTResult:
        item = await self._q.get()
        if item is None:
            raise StopAsyncIteration
        return item
