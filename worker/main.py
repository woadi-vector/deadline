"""Run the relay worker as a service for a single call.

Reads LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET and the room names
(LIVEKIT_INGEST_ROOM / LIVEKIT_PLAYOUT_ROOM, defaults to the test rooms) from the
environment, then bridges ingest -> playout until interrupted.

TEST LIMITS (live STT only): the shared UsageLimiter (stt.py) enforces the aggregate
usage budget (STT_SPENDING_CAP_USD) and the wall-clock test window
(WALL_CLOCK_LIMIT_S, default 300 s). The window starts when the FIRST Deepgram stream
opens, not at worker boot, and both usage and the window start are persisted in
USAGE_STATE_FILE across restarts. When either is exhausted, active streams are closed
and this process stops the worker; callers see "Operator unavailable".
"""
import asyncio
import logging
import os
import signal

import bridge
from stt import get_limiter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")


async def main() -> None:
    url = os.environ["LIVEKIT_URL"]
    api_key = os.environ["LIVEKIT_API_KEY"]
    api_secret = os.environ["LIVEKIT_API_SECRET"]
    ingest_room = os.environ.get("LIVEKIT_INGEST_ROOM", "deadline-ingest")
    playout_room = os.environ.get("LIVEKIT_PLAYOUT_ROOM", "deadline-playout")

    limiter = get_limiter() if os.environ.get("DEEPGRAM_API_KEY") else None
    if limiter is not None and limiter.exhausted_reason():
        log.error("refusing to start: %s (%s)", limiter.exhausted_reason(), limiter.report())
        return

    worker = bridge.BridgeWorker(url, api_key, api_secret, ingest_room, playout_room)
    await worker.start()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(s, stop.set)
        except NotImplementedError:  # Windows
            pass

    async def limit_watchdog():
        while not stop.is_set():
            await asyncio.sleep(1)
            if limiter is not None:
                reason = limiter.exhausted_reason()
                if reason:
                    log.warning("TEST LIMIT: %s (%s); stopping worker", reason, limiter.report())
                    stop.set()
                    return

    watchdog = asyncio.create_task(limit_watchdog())
    log.info("worker running. ingest=%s playout=%s | mode=%s", ingest_room, playout_room, worker.mode_label)
    try:
        await stop.wait()
    finally:
        watchdog.cancel()
        try:
            await watchdog
        except (asyncio.CancelledError, Exception):
            pass
        await worker.stop()
        if limiter is not None:
            limiter.flush()
            log.info("final usage: %s", limiter.report())
        log.info("worker stopped cleanly")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
