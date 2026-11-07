r"""Local mock of Deepgram's streaming /v1/listen WebSocket (NO external calls).

Used to verify the live code path (adapter, bridge, browser UI) without billing.
It does NOT recognize speech: every ~0.5 s of received audio it returns an empty
final Results message covering that processed interval (as Deepgram does for
silence). That exercises release-boundary handling and relay, not recognition.

Enforced on every connection (connection rejected otherwise):
  - query mip_opt_out=true, model=nova-3, encoding=linear16
  - an "Authorization: Token ..." header (the value is never logged)

Run standalone:  worker\.venv\Scripts\python.exe tests\mock_deepgram.py --port 8765
"""
import argparse
import asyncio
import json
import sys

from aiohttp import WSMsgType, web

STATS = {"connections": 0, "rejected": 0, "audio_seconds": 0.0, "finalize": 0, "close_stream": 0}


async def listen(request: web.Request) -> web.StreamResponse:
    q = request.query
    auth = request.headers.get("Authorization", "")
    problems = []
    if q.get("mip_opt_out") != "true":
        problems.append("mip_opt_out!=true")
    if q.get("model") != "nova-3":
        problems.append("model!=nova-3")
    if q.get("encoding") != "linear16":
        problems.append("encoding!=linear16")
    if not auth.startswith("Token ") or len(auth) <= len("Token "):
        problems.append("missing Authorization token")
    if problems:
        STATS["rejected"] += 1
        print(f"MOCK REJECT: {', '.join(problems)}", flush=True)
        return web.Response(status=400, text="rejected")

    sr = int(q.get("sample_rate", "48000"))
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    STATS["connections"] += 1
    print(f"MOCK CONNECT #{STATS['connections']}: mip_opt_out=true sample_rate={sr}", flush=True)

    received = 0      # samples received
    emitted_to = 0    # samples covered by emitted finals
    chunk = sr // 2   # emit a final every 0.5 s of audio

    async def emit_final(upto: int, from_finalize: bool = False) -> None:
        nonlocal emitted_to
        if upto <= emitted_to:
            return
        msg = {
            "type": "Results",
            "start": emitted_to / sr,
            "duration": (upto - emitted_to) / sr,
            "is_final": True,
            "speech_final": False,
            "from_finalize": from_finalize,
            "channel": {"alternatives": [{"transcript": "", "confidence": 0.0, "words": []}]},
        }
        emitted_to = upto
        await ws.send_str(json.dumps(msg))

    async for msg in ws:
        if msg.type == WSMsgType.BINARY:
            received += len(msg.data) // 2
            STATS["audio_seconds"] += len(msg.data) / 2 / sr
            while received - emitted_to >= chunk:
                await emit_final(emitted_to + chunk)
        elif msg.type == WSMsgType.TEXT:
            kind = json.loads(msg.data).get("type")
            if kind == "Finalize":
                STATS["finalize"] += 1
                await emit_final(received, from_finalize=True)
            elif kind == "CloseStream":
                STATS["close_stream"] += 1
                await emit_final(received, from_finalize=True)
                await ws.send_str(json.dumps({"type": "Metadata", "duration": received / sr}))
                await ws.close()
                break
        elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
            break
    print(f"MOCK CLOSE: stats={STATS}", flush=True)
    return ws


def make_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/v1/listen", listen)
    return app


async def start_mock(port: int = 0) -> web.AppRunner:
    """Start the mock; port=0 picks a free port (read it from runner.addresses)."""
    runner = web.AppRunner(make_app())
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    return runner


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    print(f"mock deepgram on ws://127.0.0.1:{args.port}/v1/listen (no external calls)", flush=True)
    try:
        web.run_app(make_app(), host="127.0.0.1", port=args.port, print=None)
    except KeyboardInterrupt:
        sys.exit(0)
