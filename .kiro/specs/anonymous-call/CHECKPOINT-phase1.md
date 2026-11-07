# Phase 1 Checkpoint — server-enforced isolation + failure hold

Status: **Phase 1 gate passed (5/5 automated tests), client builds, identity redaction NOT implemented.**

## What this proves

A two-person anonymous call where the only audio either caller can hear is worker-relayed, with server-enforced track isolation that survives a modified caller client, and a failure hold that never falls back to direct audio.

Isolation rests on **token grants** (JWT-signed, unforgeable) across a **two-room split**:
- Ingest room: callers `canPublish=true, canSubscribe=false` (publish mic, cannot subscribe — so a modified caller can't reach the partner's raw track even if the partner loosens publication). Worker subscribes.
- Playout room: callers `canSubscribe=true, canPublish=false` (hear only the worker's cleaned tracks; can't inject audio). Worker publishes.

This was chosen after verifying LiveKit has no server-enforced per-track subscribe deny a client cannot override (publisher-side permission is caller-controlled; server unsubscribe is not persistent; `ParticipantPermission` is boolean-only). See `design.md` §3.

## Test results (live, local livekit-server v1.13.11)

```
PASS A: attacker cannot subscribe to partner raw mic (canSubscribe=false)  [saw_pub=True audio_delivered=False]
PASS B: caller cannot publish in playout (canPublish=false)                [raised=True]
PASS C: both callers receive processed audio only via the worker            [A_frames=487 B_frames=475 A_tracks=1 B_tracks=1]
PASS D: worker failure holds (no bypass) then resumes from fresh boundary   [hold_delta=0 resume_delta=879]
PASS E: relay passes identifiable audio; each caller hears only the partner [A_freq=660Hz rms=14077 B_freq=440Hz rms=14212]
5/5 passed  (exit 0)
```
- A: the partner's mic track exists but the attacker (caller token) receives none of it.
- B: a caller token cannot publish in playout (server rejects).
- C: each caller receives exactly one track — the worker's output for them.
- D: on worker stop, the stream halts (0 new frames after drain); on restart it resumes from a fresh boundary (no backlog flush).
- E: caller A publishes 440 Hz, B publishes 660 Hz. A receives 660 Hz (B's tone), B receives 440 Hz (A's tone) — non-silent, and each hears only the partner (no self-echo).

## Exact run commands (Windows / PowerShell)

Prereqs: Python 3.12, Node 24, the worker venv at `worker/.venv` (livekit-agents 1.8.10), client deps installed.

```pwsh
# 1. Start the local LiveKit server (native binary; Docker daemon was down — alternative kept in docker-compose.yml)
.\bin\livekit-server.exe --config livekit.local.yaml --node-ip 127.0.0.1

# 2. Run the Phase 1 + audio verification tests (new terminal)
$env:LIVEKIT_URL='ws://localhost:7880'
$env:LIVEKIT_API_KEY='devkey'
$env:LIVEKIT_API_SECRET='<secret from .env>'
worker\.venv\Scripts\python.exe tests\test_isolation.py

# 3. Build the client
cd client
npm run build

# 4. (Manual two-browser check) start the worker for the fixed call rooms, then the UI
cd worker ; .\.venv\Scripts\python.exe main.py      # joins deadline-ingest / deadline-playout
cd client ; npm run dev                              # open http://localhost:3000 in two browsers, distinct nicknames
```

## Changed / created files

- Specs: `.kiro/specs/anonymous-call/{requirements,design,tasks}.md`, this `CHECKPOINT-phase1.md`
- Worker: `worker/tokens.py`, `worker/bridge.py` (two-room relay + failure hold), `worker/main.py`, `worker/.env.example`
- Client: `client/lib/livekit.ts`, `client/app/api/token/route.ts`, `client/app/{layout,globals.css,page.tsx}`, `client/.env.local.example`, `client/package.json` (livekit-server-sdk 2.19.2, livekit-client 2.23.0)
- Tests: `tests/test_isolation.py`
- Root: `.gitignore`, `LICENSE` (MIT), `README.md`, `.env.example`, `livekit-dev.yaml`, `docker-compose.yml`, `livekit.local.yaml` + `.env` (gitignored)
- Bin: `bin/livekit-server.exe` (gitignored)

## Known limitations (honest)

- **Identity redaction is NOT implemented.** Phase 1 relays unredacted (pass-through) audio. The UI is labeled "Technical test — identity redaction is not implemented."
- Identifiable-audio test uses synthetic sine tones; natural-speech redaction, contextual identifiers (names/employers), evasion, and cross-call clues are out of scope for this phase.
- Failure hold is exercised via worker disconnect (stop→resume). The queue-overflow watermark guard in `bridge.py` is implemented but not separately load-tested under sustained backlog.
- The two-browser UI test is manual; the automated tests use the `livekit` rtc SDK as participants, which is stronger for the isolation property than a browser.
- Docker daemon was down during this work; the verified path is the native binary. `docker-compose.yml` + `livekit-dev.yaml` are kept but the Docker path is unverified (config now uses the v1.13 `keys` map + `rtc.udp_port` schema).
- No external STT / billable calls were made. Deepgram is disabled until credentials and a spending cap are supplied.
- Benign "Attempted to drop unknown FFI handle" lines appear during teardown; they do not affect results.

## Next task (Phase 2 — buffered redaction; do NOT start until reviewed)

1. Swappable STT interface; Deepgram Nova-3 backend, **disabled** until credentials/cap supplied; local offline STT stub for development without billable calls.
2. Holdback ring buffer + release scheduler gated by the processing watermark.
3. Processing watermark (FR-9): releasable frontier = committed STT result + detector run; a timer never releases unprocessed spans; interim transcript revisions do not advance the frontier.
4. Sample-domain replacement with telephone-band static + measured padding (replace, not overlay).
5. Initial detector rules: phone numbers (digits and numbers spoken as words), emails, explicit self-introductions.

Then Phase 3 scripted tests (numbers-as-words, identifier crossing chunks, recognition revisions, false positives such as age/height/dog count) and Phase 4 measurement/decision.
