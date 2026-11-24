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

# Optional scripted mode (--script): fixed FICTIONAL words per 0.5 s chunk, to exercise the
# digit-pattern diagnostic end to end. Each entry: (tokens, speech_final). Forms are guesses at
# numerals=true output, not real Deepgram output. 555-01xx numbers are reserved for fiction.
SCRIPT_DIGITS = [
    (["my", "number", "is"], False), (["555-0100"], True), ([], False),
    (["i'm", "28"], True), (["years", "old"], True), ([], False),
    (["call", "me", "at", "555"], True), (["0142"], True), ([], False),
    (["it", "was", "$45"], True), (["555,0199"], True), ([], False),
]
# Fictional email forms (guesses at recognizer formatting; example.com is reserved), including a
# split with ~4 s of silent chunks between the local part and the domain.
SCRIPT_EMAILS = [
    (["my", "email", "is", "cedar.test@example.com"], True), ([], False),
    (["my", "email", "is", "cedar", "dot", "test"], True), ([], False), ([], False), ([], False),
    ([], False), ([], False), ([], False), ([], False), (["at", "example.com"], True), ([], False),
    (["i'm", "at", "home"], True), (["it", "costs", "2.50"], True), ([], False),
]
SCRIPT: list = []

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
    step = 0          # position in SCRIPT (scripted mode only)

    async def emit_final(upto: int, from_finalize: bool = False) -> None:
        nonlocal emitted_to, step
        if upto <= emitted_to:
            return
        start, dur = emitted_to / sr, (upto - emitted_to) / sr
        words, speech_final = [], False
        if SCRIPT and not from_finalize:
            # Scripted fictional words spread over this chunk. NOT recognition: fixed text.
            toks, speech_final = SCRIPT[step % len(SCRIPT)]
            step += 1
            if toks:
                w = dur / len(toks)
                words = [{"word": t, "start": start + i * w, "end": start + (i + 1) * w}
                         for i, t in enumerate(toks)]
        msg = {
            "type": "Results",
            "start": start,
            "duration": dur,
            "is_final": True,
            "speech_final": speech_final,
            "from_finalize": from_finalize,
            "channel": {"alternatives": [{"transcript": " ".join(x["word"] for x in words),
                                          "confidence": 0.0, "words": words}]},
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
    ap.add_argument("--script", choices=["digits", "emails"], help="emit fixed fictional words (not recognition)")
    args = ap.parse_args()
    if args.script:
        SCRIPT[:] = SCRIPT_DIGITS if args.script == "digits" else SCRIPT_EMAILS
        print("SCRIPTED mode: fixed fictional words, not recognition", flush=True)
    print(f"mock deepgram on ws://127.0.0.1:{args.port}/v1/listen (no external calls)", flush=True)
    try:
        web.run_app(make_app(), host="127.0.0.1", port=args.port, print=None)
    except KeyboardInterrupt:
        sys.exit(0)
