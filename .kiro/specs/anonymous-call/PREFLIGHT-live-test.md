# Live-Test Preflight

**No external calls have been made. This document is preparation only.**
Awaiting explicit live-test authorization from the user.

---

## 1. Credential presence (values not printed)

```
DEEPGRAM_API_KEY present:     False
STT_SPENDING_CAP_USD present: False
WALL_CLOCK_LIMIT_S present:   False (defaults to 300 = 5 minutes)
```

Credentials are **not yet set**. When you supply them, add to `worker/.env`:
```
DEEPGRAM_API_KEY=<your-key>
STT_SPENDING_CAP_USD=<your-cap>     # must match your Deepgram prepaid balance
WALL_CLOCK_LIMIT_S=300               # 5-minute hard stop (optional, defaults to 300)
```

## 2. MIP opt-out — verified in code

`mip_opt_out=True` is set in `DeepgramSTT.__init__()` (line 206 of `worker/stt.py`),
which runs on every `start()` call — one per caller track. Every Deepgram WebSocket
connection sends `mip_opt_out=True`.

With `mip_opt_out=True`:
- Audio and transcripts are held only for processing duration, then deleted.
- No retention for model improvement.
- Usage metadata (no audio/text) is retained for 90 days.
- Verify per key: Deepgram Console → Usage → Logs → confirm `mip_opt_out: true`.

## 3. Five-minute wall-clock stop

`WALL_CLOCK_LIMIT_S` (default 300) is a hard wall-clock limit in `worker/main.py`.
A watchdog task checks every 5 seconds; when the limit is reached, the worker stops
gracefully (disconnects, unpublishes tracks, cleans up). This is independent of the
usage budget.

## 4. Aggregate usage budget — persistent across restarts

The `UsageLimiter` in `worker/stt.py` is **file-backed** (`worker/.usage_state.json`,
gitignored). On startup, it loads accumulated minutes from the file. On each
`RECOGNITION_USAGE` event from Deepgram, it records minutes and writes the file.
If the worker restarts, usage carries over. Once `STT_SPENDING_CAP_USD / $0.0077`
minutes are consumed, no new STT connections are made.

**Deepgram does not offer a project-level hard spending cap** (verified Nov 2026).
The only provider-side guard is prepaid credit exhaustion. Buy a fixed prepaid
balance and set `STT_SPENDING_CAP_USD` to match it. The local limiter covers the
happy path and worker restarts; only a crash between `record()` and file write can
lose at most one usage chunk.

To reset usage for a fresh test session: delete `worker/.usage_state.json`.

## 5. Exact local start command

```pwsh
# 1. Start the local LiveKit server (if not already running)
.\bin\livekit-server.exe --config livekit.local.yaml --node-ip 127.0.0.1

# 2. Start the worker (reads env from worker/.env, includes Deepgram credentials when set)
cd worker
.\.venv\Scripts\python.exe main.py

# 3. Start the client
cd client
npm run dev
# Open http://localhost:3000 in two browsers with distinct nicknames
```

The worker logs its STT mode on startup:
- `HOLD (no STT configured — ...)` if credentials are absent (fail-closed, audio held)
- `DEEPGRAM (live; cap ...)` if credentials are present
- `LOCAL_TEST_RELAY (unredacted, auto-commit watermark)` if `LIVEKIT_LOCAL_TEST_RELAY=1`

## 6. Scripted test protocol (fictional data)

**Two consenting adult testers, two browsers, ~5 minutes total.**
All names, numbers, and emails below are fictional or reserved.

### Setup
- Caller A nickname: **Cedar**
- Caller B nickname: **Maple**
- Both open `http://localhost:3000`, enter their nickname, pick up the handset.

### Test sequence (one tester reads each line aloud; the other reports what they hear)

**A. Ordinary conversation (test natural relay):**
1. Cedar: "Hi Maple, how's your evening going?"
2. Maple: "Not bad, just relaxing at home. You?"
3. Cedar: "Pretty good. Nice to talk without seeing each other."

**B. Direct identifiers (test masking):**
4. Cedar: "My name is Cedar." → Maple should hear static over "Cedar".
5. Cedar: "Call me at five five five zero one zero zero." (555-0100, ITU-T reserved) → Maple should hear static.
6. Cedar: "Email me at cedar at example dot com." → Maple should hear static.
7. Cedar: "My number is five five five one two three four." → Maple should hear static.

**C. Identifier split by pauses (test cross-chunk + provisional prefix):**
8. Cedar: "It's five five five [pause 2 seconds] zero one zero zero." → Maple reports what they heard.
   - If the pause-gap mitigation works, the first "five five five" is masked (provisional prefix).
   - If not, the first three digits may leak. Record honestly.

**D. Harmless numbers (test false positives):**
9. Cedar: "I'm twenty-eight years old." → Maple should hear "twenty-eight" clearly (not masked).
10. Cedar: "I have three dogs." → Maple should hear "three dogs" clearly.
11. Cedar: "I live on street forty-two." → Maple should hear "forty-two" clearly.

**E. One-way delay measurement:**
12. Cedar says a short word ("mark") and notes the clock time. Maple notes when they hear it.
    Record: `delay = hear_time - speak_time`. Repeat 3 times in each direction (A→B and B→A).

### Report template (fill in after the test)

```
AUDIBLE LEAKS:
  - Line 4 ("My name is Cedar"): heard/not heard? ____
  - Line 5 (555-0100): heard/not heard? ____
  - Line 6 (email): heard/not heard? ____
  - Line 7 (555-1234): heard/not heard? ____
  - Line 8 (split by pause): first three digits heard/not heard? ____

FALSE POSITIVES (harmless speech masked):
  - Line 9 (age): masked/clear? ____
  - Line 10 (dogs): masked/clear? ____
  - Line 11 (street): masked/clear? ____

ACTUAL DELAY (one-way, seconds):
  A→B: trial 1=____ 2=____ 3=____  mean=____
  B→A: trial 1=____ 2=____ 3=____  mean=____

CONVERSATION QUALITY:
  natural / tolerable / unusable (circle one)

WORKER LOG EVENTS:
  leaks: ____  misses: ____  holds: ____  (from worker stdout)

USAGE:
  minutes used: ____  (from worker stop log)

THIS TEST DOES NOT GUARANTEE ANONYMITY.
It measures the redaction pipeline on a small scripted sample. Cross-call clues,
contextual identification, and any identifier the detector misses remain possible
leaks. Results are honest measurements, not a safety guarantee.
```

---

## Known limitations (honest, carried forward)

1. **Deepgram has no enforceable hard spending cap.** Only prepaid credit exhaustion
   stops calls. The local UsageLimiter covers worker restarts but not crashes between
   record() and file write.
2. **Provisional prefix masking is a false-positive tradeoff.** Any 3+ consecutive
   digit-words are masked until resolved. Short sequences like "one two three" (counting)
   are masked until the next commit shows they're not a phone number.
3. **A leaked prefix cannot be undone.** If a span is detected after its prefix was
   released without a provisional in effect, the leaked samples are gone. The suffix is
   masked; a `leak:{kind}` event records it.
4. **Live STT not yet tested.** All pipeline coverage is from deterministic fixtures.
5. **`eos_end_time` maps to the last word's end**, not the full silence that triggered
   endpointing. The silent tail releases on the next commit, not on the EOS itself —
   conservative but safe.
6. **This test does not guarantee anonymity.** It measures masking on a scripted
   sample with fictional data. Real callers, real accents, and real conversation
   patterns may behave differently.
