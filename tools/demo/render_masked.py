r"""Render what the other caller would hear: run a recorded WAV through the worker's real
redaction pipeline, offline, and write the released audio.

Use the wrappers, which set the environment exactly like the worker launchers:
  tools\demo\render-mock.ps1  -In a.wav [-In b.wav] [-Script digits]   (free, local mock; NOT recognition)
  tools\demo\render-live.ps1  -WindowId <id> -In a.wav [-In b.wav]     (BILLABLE; explicit authorization only)

How it matches a live call:
  - 20 ms frames are pushed at real-time speed into the same RedactionPipeline, Detector and
    DeepgramSTT adapter the bridge uses (holdback 2.5 s, max hold 4 s, pad 150 ms, Finalize
    after 1.5 s unchecked). A hold discards the backlog and restarts STT, as in bridge.py.
  - Only audio the pipeline releases is written. Anything held or discarded is silence.
  - Output is aligned to the input timeline (the ~3 s live delay is removed so the demo can
    show "said" and "heard" on one timeline). The JSON says so.

What it writes (no transcript, no word text, no word timestamps):
  <out>.wav        the released audio, 48 kHz mono 16-bit
  <out>.json       masked ranges (seconds, derived by comparing input and output samples),
                   held ranges (never released), pipeline event kinds, settings, STT mode
It prints counts only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import wave
from pathlib import Path
from urllib.parse import urlparse

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))

from detector import Detector  # noqa: E402
from redaction import RedactionPipeline  # noqa: E402
from stt import DeepgramSTT, get_limiter  # noqa: E402

SR = 48000
FRAME = 960  # 20 ms
HOLDBACK_MS = int(os.environ.get("HOLDBACK_MS", "2500"))
MAX_HOLD_MS = 4000
PAD_MS = 150
FINALIZE_AFTER_MS = int(os.environ.get("FINALIZE_AFTER_MS", "1500"))
TAIL_S = 4.0  # trailing silence so the last words clear the holdback


def read_wav(path: Path) -> np.ndarray:
    """16-bit PCM WAV -> mono int16 at 48 kHz (downmix; linear resample if needed)."""
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise SystemExit(f"{path.name}: needs 16-bit PCM WAV (got {8 * w.getsampwidth()}-bit)")
        ch, rate, n = w.getnchannels(), w.getframerate(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float64)
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if rate != SR:
        t_in = np.arange(len(x)) / rate
        t_out = np.arange(int(len(x) * SR / rate)) / SR
        x = np.interp(t_out, t_in, x)
    return np.clip(np.round(x), -32768, 32767).astype("<i2")


def ranges(mask: np.ndarray, min_gap: int = SR // 100) -> list[list[float]]:
    """Boolean per-sample mask -> merged [start_s, end_s] ranges (gaps under 10 ms merged)."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    out, s, prev = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - prev > min_gap:
            out.append([round(s / SR, 3), round((prev + 1) / SR, 3)])
            s = i
        prev = i
    out.append([round(s / SR, 3), round((prev + 1) / SR, 3)])
    return out


async def render(src: np.ndarray) -> tuple[np.ndarray, np.ndarray, list[str], int]:
    pcm_all = np.concatenate([src, np.zeros(int(TAIL_S * SR), dtype="<i2")])
    out = np.zeros_like(pcm_all)
    released = np.zeros(len(pcm_all), dtype=bool)
    pipe = RedactionPipeline(SR, holdback_ms=HOLDBACK_MS, max_hold_ms=MAX_HOLD_MS, pad_ms=PAD_MS,
                             detector=Detector(), auto_commit=False)
    events: list[str] = []
    holds = 0
    finalize_after = int(FINALIZE_AFTER_MS * SR / 1000)
    dg: DeepgramSTT | None = None
    drain: asyncio.Task | None = None

    async def feed(stt: DeepgramSTT) -> None:
        async for result in stt.results():
            pipe.push_result(result)

    async def start() -> None:
        nonlocal dg, drain
        cand = DeepgramSTT.from_env()
        if cand is None:
            raise SystemExit("STT not configured (key or spending cap missing); refusing to render")
        await cand.start()
        dg, drain = cand, asyncio.create_task(feed(cand))

    async def stop(graceful: bool) -> None:
        nonlocal dg, drain
        cur, task = dg, drain
        dg, drain = None, None
        if cur is not None and graceful:
            try:
                await cur.finish()
            except Exception:
                pass
        if task is not None:
            if graceful:
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
                except Exception:
                    pass
            task.cancel()
        if cur is not None:
            await cur.stop()

    def take(frames) -> None:
        for start, cleaned in frames:
            a = np.frombuffer(cleaned, dtype="<i2")
            out[start:start + len(a)] = a
            released[start:start + len(a)] = True

    await start()
    t0 = time.monotonic()
    for i in range(0, len(pcm_all), FRAME):
        chunk = pcm_all[i:i + FRAME].tobytes()
        pipe.push_frame(chunk)
        if dg is not None:
            if not await dg.push_audio(chunk):
                await stop(graceful=False)
            elif pipe.buffered_depth > finalize_after:
                await dg.finalize()
        if pipe.check_failure() == "hold":
            holds += 1
            await stop(graceful=False)
            await start()
        take(pipe.drain())
        events.extend(pipe.events)
        pipe.events.clear()
        # real-time pacing: frame i+FRAME is due at (i+FRAME)/SR seconds
        delay = t0 + (i + FRAME) / SR - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
    await stop(graceful=True)
    take(pipe.drain())
    events.extend(pipe.events)
    n = len(src)
    return out[:n], released[:n], events, holds


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inputs", action="append", required=True, help="16-bit PCM WAV (repeatable)")
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    host = urlparse(os.environ.get("DEEPGRAM_URL", "")).hostname or "api.deepgram.com"
    mock = host in ("127.0.0.1", "localhost", "::1")
    scripted = os.environ.get("DEMO_MOCK_SCRIPT", "")
    stt_label = (f"LOCAL MOCK ({'scripted ' + scripted + ': fixed fictional words, ' if scripted else ''}"
                 "not recognition)") if mock else "Deepgram Nova-3 streaming (mip_opt_out=true)"
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in map(Path, args.inputs):
        src = read_wav(p)
        heard, released, events, holds = asyncio.run(render(src))
        masked = released & (heard != src)
        held = ~released
        wav_out = out_dir / f"{p.stem}.heard.wav"
        json_out = out_dir / f"{p.stem}.heard.json"
        with wave.open(str(wav_out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(heard.tobytes())
        kinds = sorted({e for e in events})
        meta = {
            "source": p.name,
            "stt": stt_label,
            "pipeline": {"holdback_ms": HOLDBACK_MS, "max_hold_ms": MAX_HOLD_MS, "pad_ms": PAD_MS,
                         "finalize_after_ms": FINALIZE_AFTER_MS, "mask_open_prefixes": True},
            "timeline": "aligned to the input; the live ~3 s delay is removed for display",
            "duration_s": round(len(src) / SR, 3),
            "masked": ranges(masked),
            "held": ranges(held),
            "event_kinds": kinds,
            "event_counts": {k: events.count(k) for k in kinds},
            "hold_discards": holds,
            "note": "Masked and held ranges come from comparing input and output samples. "
                    "No transcript or word timing is stored. Absence of a leak event is not evidence of safety.",
        }
        json_out.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        print(f"{p.name}: {meta['duration_s']} s, masked ranges {len(meta['masked'])}, "
              f"held ranges {len(meta['held'])}, hold discards {holds}, events {meta['event_counts']}")
    lim = get_limiter()
    if lim is not None:
        lim.flush()  # persist usage (the live counter is never reset)
        print(f"usage: {lim.report()}")


if __name__ == "__main__":
    main()
