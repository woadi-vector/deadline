# Phase 2 Hardening Checkpoint

Status: **all hardening items implemented and verified. External STT still disabled.**

## Changes this pass

### 1. Fail-closed by default (`worker/bridge.py`)

`_resolve_stt_mode()` returns `auto_commit=False` (HOLD mode) unless `LIVEKIT_LOCAL_TEST_RELAY=1`
is explicitly set. There is no silent fallback. Modes:

- `LIVEKIT_LOCAL_TEST_RELAY=1` → auto-commit (watermark tracks input, audio relays unredacted).
  The UI shows a prominent red **"RELAY TEST — audio is unredacted"** banner in this mode.
- Deepgram credentials present but live wiring not complete → HOLD mode with a log warning.
- No STT configured (default) → HOLD mode; audio accumulates until `max_hold`, then discarded
  from a fresh boundary. No unredacted audio is ever released.

Test R11/R11b confirms the env-var gate.

The isolation tests pass `auto_commit=True` explicitly so audio flows; they do not set the
env var (which would affect the global module state unpredictably).

### 2. Orphan-track cleanup on reconnect/restart (`worker/bridge.py`)

`_ensure_output` unpublishes the old track (`await unpublish_track(old.pub.sid)`) before
creating a new one when the same identity re-joins. `_on_playout_disconnected` also schedules
unpublish. `stop()` awaits all tasks before disconnecting.

Test G: three repeated reconnect cycles leave `pub_count=1` and `worker_outputs=1`.

### 3. Cross-chunk detection context (`worker/redaction.py`)

`push_result` extends a rolling word context window (8 seconds) and runs the detector over
the full context, not just the current chunk. Duplicate spans are de-duplicated. The context
is cleared on fresh-boundary reset.

Test R8: a 7-digit number whose first 4 digits arrive in chunk 1 and last 3 arrive in chunk 2
is caught (all 4 frames replaced), where neither chunk alone would trigger detection.

### 4. Latency model clarified (`worker/bridge.py` and `worker/redaction.py` docstrings)

Total one-way delay = WebRTC transport + STT finalization + holdback. The holdback is a
late-revision absorption margin added *after* STT commits, not instead of it. With Deepgram
Nova-3 (~300 ms finalization), the minimum lower-bound is 300 + holdback ms. Measured in
Phase 4, not assumed.

Test R9: a 200-sample frame is not released until the watermark advances 500 samples past it,
confirming the holdback is a release gate, not a configured "end-to-end latency" label.

### 5. Miss events and diagnostics contain no spoken content (`worker/redaction.py`, `worker/bridge.py`)

`events` stores only `"miss:<kind>"` or `"hold:discard_backlog"` — no word text, timestamps,
or PCM. `bridge.py` logs only `src_identity[:4]` in pipeline event lines.

Test R10: late-revision miss events are `"miss:phone"` (two parts, both alpha); no text or
numbers are present.

## Test results

### Live isolation + relay (real rtc, local server) — 9/9, exit 0

```
PASS A  attacker cannot subscribe to partner raw mic
PASS B  caller cannot publish in playout
PASS C  both callers receive processed audio only via the worker (1 track each)
PASS D  failure holds; resumes from fresh boundary (hold_delta=0, resume_delta=925)
PASS E  identifiable audio relayed; each caller hears only the partner
PASS F1 own reflected output denied under manual subscribe
PASS F2 after reconnect, still hears only the partner
PASS F3 after worker restart, still hears only the partner
PASS G  repeated reconnects: pub_count=1 worker_outputs=1 (no orphan tracks)
```

### Simulated-STT redaction fixtures — 13/13, exit 0  [SIMULATED]

```
PASS R1  chunk-boundary split + replace
PASS R2  interim revision holds; commit catches full number
PASS R3  delayed results gate release behind watermark+holdback
PASS R3b late revision after release → honest miss event
PASS R4  timeout/overflow discards backlog; resumes fresh
PASS R5  burst overflow triggers hold
PASS R6  detector: phone, email, self-intro
PASS R7  padding + sample-domain overwrite (not overlay)
PASS R8  [NEW] cross-chunk span caught via rolling context
PASS R9  [NEW] holdback is release gate, not total latency label
PASS R10 [NEW] miss events: kind only, no text/timestamps
PASS R11 [NEW] fail-closed when LIVEKIT_LOCAL_TEST_RELAY unset
PASS R11b[NEW] LIVEKIT_LOCAL_TEST_RELAY=1 enables auto_commit
```

## What still requires live STT

Real recognition on natural speech, actual finalization latency, masked-span coverage
and false-positive rates on spoken identifiers, end-to-end redaction through the live bridge,
telephone-static audibility, and STT provider retention verification. `DeepgramSTT` is a
guarded stub; live wiring and pricing/retention check are pending credentials + spending cap.

## Run commands (secret not printed)

```pwsh
# redaction fixtures — no server
$env:PYTHONIOENCODING='utf-8'
worker\.venv\Scripts\python.exe tests\test_redaction.py

# isolation + relay + lifecycle (server must be running)
$env:LIVEKIT_URL='ws://localhost:7880'; $env:LIVEKIT_API_KEY='devkey'
$env:LIVEKIT_API_SECRET = (Select-String -Path worker/.env -Pattern '^LIVEKIT_API_SECRET=' | ForEach-Object { ($_ -split '=',2)[1] })
$env:PYTHONIOENCODING='utf-8'
worker\.venv\Scripts\python.exe tests\test_isolation.py
```

## Next task

Phase 3 — scripted detector tests (numbers spoken as words, cross-chunk, recognition
revisions, false positives such as age/height/dog count), followed by Phase 4 measurement
once Deepgram credentials + a spending cap are supplied.
