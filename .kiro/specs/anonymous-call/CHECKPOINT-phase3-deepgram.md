# Deepgram Adapter + Pre-Live Verification Checkpoint

Status: **Deepgram adapter implemented and compile-verified. All tests pass. No billable calls made.**

---

## Verified settings (check again before each live run)

### Pricing (Nova-3, Oct/Nov 2026)
- Streaming (PAYG): **$0.0048/min promotional** (~$0.29/hr), regular rate $0.0077/min (~$0.46/hr).
- Two callers = **two concurrent streams** = 2× per-minute rate.
- Promotional rate has no published end date; treat $0.0077/min as the conservative rate for
  the local `UsageLimiter` (which uses the regular rate to avoid under-counting).
- Source: deepgram.com/pricing, confirmed by three independent third-party checks Oct 2026.
- **Re-check before any session.** Rates are not guaranteed static.

### Retention (`mip_opt_out=True` applied on every request)
- Default: Deepgram retains audio and transcripts for model improvement (MIP).
- With `mip_opt_out=True` (set in `DeepgramSTT.__init__`): audio and transcripts are held
  only for the duration of processing, then **deleted**. Not retained, not used for training.
- Usage metadata (no audio/text) is always retained for 90 days.
- Verify via Deepgram Console → Usage → Logs: opted-out requests show `mip_opt_out: true`.
  **Verify this for every new API key before a session.**
- Source: developers.deepgram.com/trust-security/your-data

### Spending-cap enforcement (two-layer)
The local `UsageLimiter` (`worker/stt.py`) is a **process-lifetime guard only**. It tracks
accumulated Deepgram usage reported via `RECOGNITION_USAGE` events and refuses new connections
once `STT_SPENDING_CAP_USD / $0.0077` minutes are consumed. It does **not** prevent billing
if the worker process crashes mid-session.

**Required second layer: set a project-level spend cap on console.deepgram.com before any
live session.** This covers crash/restart scenarios the local limiter cannot catch.

---

## End-of-speech and silence handling

Deepgram fires `speech_final=True` (→ `SpeechEventType.END_OF_SPEECH` via livekit-agents)
after the configured endpointing pause. `DeepgramSTT.finish()` sends `end_input()` which
transmits a Finalize message to Deepgram, flushing any remaining buffered audio and returning
final transcripts. The `RedactionPipeline.push_result(is_end_of_speech=True)` path then
advances the watermark to the cursor **and sets `_eos_flush=True`**, which bypasses the holdback
in the next `drain()` call. This guarantees the last words are released rather than stuck.

Test R12 confirms this behaviour with a deterministic fixture (15/15 SIMULATED).

---

## Pause-between-chunks gap (documented limitation)

The rolling context window catches identifiers split across consecutive committed chunks.
However, if a speaker pauses mid-number for longer than `holdback_ms` *and* Deepgram fires
`speech_final` during that pause (because `endpointing_ms` was reached), the pipeline may
release frames before the continuation arrives. The first partial digits escape unredacted;
the remaining frames are redacted once the full span is committed.

**Mitigation in the adapter:**
- `endpointing_ms=300` (configurable via `DEEPGRAM_ENDPOINTING_MS`) delays `speech_final`
  on natural mid-sentence pauses.
- `holdback_ms=2500` (configurable) provides additional margin.
- Use a `holdback_ms ≥ max expected within-identifier pause`.

**This is still a gap.** A caller who pauses for >2.5 seconds between digit groups may have
the first digits released. R13 documents and verifies this behaviour honestly.

---

## What was implemented (worker/stt.py, worker/redaction.py, worker/bridge.py)

- `stt.py` — `DeepgramSTT` adapter using `livekit-plugins-deepgram` (v1.8.10):
  - Constructed from env via `from_env()` (returns None if disabled).
  - All retention/pricing settings documented and applied on every connection.
  - `finish()` → `end_input()` → Finalize flush; waits for remaining events.
  - `UsageLimiter`: tracks aggregate minutes across callers, reconnects, retries; refuses
    new connections once cap exceeded. Uses conservative $0.0077/min rate.
- `redaction.py` — `RedactionPipeline.push_result()`:
  - `is_end_of_speech=True` → watermark → cursor + `_eos_flush=True`.
  - `drain()` bypasses holdback on `_eos_flush`, then resets it.
  - `check_failure()` resets `_eos_flush` on fresh boundary.
- `bridge.py` — `_reader()`:
  - Calls `DeepgramSTT.from_env()` per source track when not in auto-commit mode.
  - Runs `_drain_stt()` concurrently (async task feeding `push_result`).
  - Calls `dg.finish()` in the `finally` block on stream end.
  - Deepgram adapter errors → fall back to HOLD mode (fail-closed), not to unredacted relay.

---

## Test results

### Live isolation + relay — 9/9, exit 0 (unchanged)
### Simulated-STT redaction fixtures — 15/15, exit 0 [SIMULATED]

New:
```
PASS R12  END_OF_SPEECH releases last words (EOS flush bypasses holdback)
PASS R13  Pause-gap limitation: first frame of partial span escapes; rest redacted (documented)
```

---

## Credential setup and first live run

**Before any live run, in this order:**

1. Create a Deepgram account; add a project-level **spend limit** on console.deepgram.com.
   This is mandatory — the local limiter alone is insufficient.
2. Generate an API key scoped to the project.
3. Verify `mip_opt_out` is honoured: Console → Usage → Logs for a test request, confirm
   `mip_opt_out: true`.
4. Set environment variables (never print or commit):
   ```pwsh
   # worker/.env — add these two lines:
   DEEPGRAM_API_KEY=<your-api-key>
   STT_SPENDING_CAP_USD=<your-local-cap>    # e.g. 1.00 for first test
   ```
5. Start the local server and the worker (no `LIVEKIT_LOCAL_TEST_RELAY`):
   ```pwsh
   .\bin\livekit-server.exe --config livekit.local.yaml --node-ip 127.0.0.1
   cd worker ; .\.venv\Scripts\python.exe main.py
   ```
6. Open `http://localhost:3000` in two browsers.

---

## Two-browser test procedure (first live session)

**Scripted Phase 3 tests (manual, two consenting adult testers):**

Before each sub-test note the start time and run command; stop if either caller reports
unexpected audio or if the reconnecting indicator appears without recovering.

**Latency measurement (one-way):**
1. Caller A speaks a timestamp aloud: "mark — [count aloud]".
2. Caller B notes when they hear the count. Record: `delay = hear_time − speak_time`.
3. Do this for 5 utterances each direction. Report min/mean/max separately for A→B and B→A.
4. The holdback (2.5 s) should be visible as a lower bound on every reading; add actual
   STT finalization latency on top.

**Identifier detection (scripted):**
5. Caller A says: "My number is five five five one two three four." B must hear static, not the number.
6. Caller A says a 10-digit number as words. B must hear static.
7. Caller A says: "My name is Cedar." B must hear static over the name.
8. Caller A says: "You can reach me at cedar at gmail dot com." B must hear static.

**False positives (scripted):**
9. Caller A says: "I'm twenty-eight years old." B must hear "twenty-eight", unmasked.
10. Caller A says: "I have three dogs." B must hear "three dogs", unmasked.

**Recognition revision across chunk:**
11. Caller A says "five — [pause 1 sec] — five five one two three four" (7 digits total,
    pausing after the first). If the pause-gap limitation triggers, the first "five" may
    escape. Record and report honestly.

**Conversational usability:**
12. Both callers have a two-minute free conversation. Neither reads back verbatim what they
    heard. Rate: comfortable / tolerable / unusable.

**Record for the Phase 4 report:**
- One-way latency (A→B and B→A, 5 readings each).
- Which scripted identifiers were masked; which escaped.
- Any harmless speech masked (false positives).
- Whether the pause-gap limitation triggered.
- Conversational usability rating.
- Any reconnecting events, holds, or unexpected states.

---

## Known limitations (honest)

1. **Live STT not yet tested.** All coverage claims are from deterministic fixtures.
2. **Pause-gap**: a sufficiently long pause mid-identifier may release the first partial
   digits before completion. Documented in R13 and the `stt.py` module docstring.
3. **Contextual identifiers** (names not in an explicit intro, employers, evasion) are not
   detected. Narrow detector scope is intentional for this milestone.
4. **Cross-call clues** and conversational context identification are out of scope.
5. **`UsageLimiter` is process-scoped**: a crash resets the counter. Project-level spend cap
   on Deepgram console is mandatory.
6. **mip_opt_out must be verified** in the Deepgram console before each session; the
   adapter sets it programmatically but the per-key default on the Deepgram account side
   is not modified.

---

## Run commands (secret not printed)

```pwsh
# Redaction fixtures (no server, no billable calls)
$env:PYTHONIOENCODING='utf-8'
worker\.venv\Scripts\python.exe tests\test_redaction.py

# Isolation + relay (server must be running)
$env:LIVEKIT_URL='ws://localhost:7880'; $env:LIVEKIT_API_KEY='devkey'
$env:LIVEKIT_API_SECRET = (Select-String -Path worker/.env -Pattern '^LIVEKIT_API_SECRET=' | ForEach-Object { ($_ -split '=',2)[1] })
$env:PYTHONIOENCODING='utf-8'
worker\.venv\Scripts\python.exe tests\test_isolation.py
```
