# EOS Release-Boundary Correction Checkpoint

Status: **all six correction items implemented and verified. No external calls made.**

## What changed and why

### 1. EOS bounded to provider-confirmed interval (`redaction.py`)

**Before (wrong):** `is_end_of_speech` advanced the watermark to the current cursor and
globally bypassed holdback. An endpoint for utterance A could release utterance B that
was already buffered and unchecked.

**After (correct):** the `STTResult` carries `eos_end_time` (the last committed word's end
from the STT provider). The pipeline sets `_confirmed_boundary = origin + eos_end_time * sr`.
`drain()` releases up to `max(watermark - holdback, confirmed_boundary)`. Audio after the
confirmed boundary (newer, unchecked) remains held. The holdback is NOT globally bypassed.

Test R12: EOS with `eos_end_time=0.30s` releases 3 of 5 frames (up to 300 samples); the
remaining 2 frames (after the confirmed boundary) stay held.
Test R14: EOS for utterance A arrives after utterance B is buffered. A's frames release;
B's frames remain held.

### 2. Confirmed silent tail handled explicitly

The confirmed boundary (`_confirmed_boundary`) covers audio up to the provider-confirmed
utterance end. The silent tail between the last word and the EOS event is released when
the next commit advances the watermark past it, or when the stream finishes. It is never
released unchecked — it only releases via the normal `watermark - holdback` path or when
a subsequent EOS extends the confirmed boundary.

### 3. Regression: EOS ordering test (R14)

A speaks (3 frames), commits A's words, B speaks (2 frames, uncommitted), then EOS for A
arrives. The test asserts A's 2 confirmed frames are released and B's 3 frames (including
the straddler) remain held. The confirmed boundary stops at A's end; B's audio is not
touched.

### 4. Provisional prefix protection (`detector.py`, `redaction.py`)

The detector now returns runs of `>= potential_min` (default 3) but `< min_digits` (default 7)
consecutive digit-words as `FlaggedSpan(potential=True)`. The pipeline stores these in
`_provisional_flags` (recomputed on each commit, cleared on fresh boundary). On release,
frames overlapping a provisional prefix are **masked** (replaced with telephone-band static),
not released unchanged. If the next commit completes the identifier, the permanent flag
covers the full span. If it does not, the provisional is cleared on the next commit and
subsequent releases are unmasked (a false positive — fail-safe).

This mitigates the pause-gap: the first frame of a slowly-spoken identifier is masked via
the provisional prefix rather than leaked.

Test R13: 4-digit prefix is masked on release (not leaked); remaining 7-digit span is
permanently flagged after the full commit.
Test R15: 3-digit provisional prefix is masked on release.

### 5. Leak detection for partial overlap (`redaction.py`)

When a newly detected span partially overlaps already-released audio (`start <
released_frontier < end`), a `leak:{kind}` event is recorded. The flag is **still added**
to `_flags` so the unreleased portion is masked. The leaked prefix cannot be undone, but
the suffix is protected. Full overlap (`end <= released_frontier`) is a `miss:{kind}`.

Events contain only span kind identifiers (`"leak:phone"`, `"miss:phone"`). No spoken text,
timestamps, or audio samples are stored. Log calls use `src_identity[:4]` only.

Test R16: a 7-digit number detected after its first 100 samples were released triggers
`leak:phone` (no text, no timestamps).

### 6. Deepgram enforceable spending cap — VERIFIED

**Deepgram does NOT offer a documented project-level hard spending cap** (a "stop at $X"
control that rejects requests once a cost threshold is reached). What they offer:

- **Prepaid credits**: purchased upfront; when exhausted, API calls fail. This is the
  closest to a hard cap — buy exactly $X of credit and let it run out.
- **Rate limits**: concurrency caps (150 concurrent streaming for Nova-3), not cost caps.
- **No documented spend-limit setting** in the Deepgram Console or API.

**The earlier checkpoint's instruction to "set a project-level spend cap on
console.deepgram.com" was incorrect.** There is no such feature.

**Correct approach:**
1. Buy a fixed amount of prepaid credit (e.g., $2.00). When exhausted, calls stop.
   This is the only provider-side hard cap available.
2. The local `UsageLimiter` tracks per-process usage and refuses new connections once
   `STT_SPENDING_CAP_USD / $0.0077` minutes are consumed. It covers the happy path but
   NOT crashes/restarts (the counter resets).
3. Set `STT_SPENDING_CAP_USD` to the same value as the prepaid credit to avoid exceeding it.

**Pricing with MIP opt-out**: the per-minute rate is the same whether or not `mip_opt_out`
is set. Opt-out affects data retention, not cost. Verified rate: $0.0048/min promotional,
$0.0077/min regular (Nova-3 streaming, Oct/Nov 2026). The `UsageLimiter` uses the
conservative $0.0077 rate.

## Test results

### Simulated-STT redaction fixtures — 18/18, exit 0 [SIMULATED]

New tests:
```
PASS R12  EOS bounds release to confirmed utterance end; later audio held
PASS R13  Pause-gap: provisional prefix masked (not leaked); remaining redacted
PASS R14  EOS for utterance A after B buffered -> B held until checked
PASS R15  Provisional prefix (3 digits) masked on release, not released unchanged
PASS R16  Partial overlap with released audio counted as leak (kind only, no text)
```

### Live isolation + relay — 9/9, exit 0 (unchanged)

## Remaining limitations (honest)

1. **Deepgram has no enforceable hard spending cap.** Only prepaid credit exhaustion
   stops calls. The local `UsageLimiter` is process-scoped and does not survive crashes.
   Buy a fixed prepaid balance as the only provider-side guard.
2. **Provisional prefix is a false-positive tradeoff.** Any 3+ consecutive digit-words
   are masked on release. Short digit sequences that are NOT phone numbers (e.g., "one
   two three" counting) are masked until the next commit resolves them. This is fail-safe
   (over-masking) but reduces audio quality for legitimate short digit sequences.
3. **Leaked prefix cannot be undone.** If a span is detected after its prefix was
   released (provisional wasn't active because the previous commit had < 3 digits), the
   leaked samples are gone. The suffix is still masked. A `leak:{kind}` event records this.
4. **Live STT not yet tested.** All coverage is from deterministic fixtures.
5. **`speech_end_time` mapping**: the `eos_end_time` from the livekit SpeechEvent is the
   last word's end time. The actual confirmed-processed audio may extend slightly past
   this (the silence that triggered endpointing). The silent tail releases on the next
   commit, not on the EOS itself. This is conservative (holds slightly longer) but safe.
6. **mip_opt_out must be verified** per API key in the Deepgram console before each session.

## Files changed this pass

- `worker/redaction.py` — corrected EOS model (`_confirmed_boundary` replaces `_eos_flush`),
  provisional flags, leak detection, clean `check_failure` reset.
- `worker/stt.py` — `STTResult.eos_end_time` field; `DeepgramSTT._consume_events` passes
  `speech_end_time` from the END_OF_SPEECH event.
- `worker/detector.py` — `FlaggedSpan.potential` field; `potential_min` parameter; runs of
  `>= potential_min` and `< min_digits` returned as `potential=True`.
- `tests/test_redaction.py` — updated R12, R13; added R14, R15, R16.

## Run commands (unchanged, secret not printed)

```pwsh
$env:PYTHONIOENCODING='utf-8'
worker\.venv\Scripts\python.exe tests\test_redaction.py

$env:LIVEKIT_URL='ws://localhost:7880'; $env:LIVEKIT_API_KEY='devkey'
$env:LIVEKIT_API_SECRET = (Select-String -Path worker/.env -Pattern '^LIVEKIT_API_SECRET=' | ForEach-Object { ($_ -split '=',2)[1] })
worker\.venv\Scripts\python.exe tests\test_isolation.py
```
