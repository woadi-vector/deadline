# Checkpoint: open-prefix masking experiment + listening-test diagnostics (2026-11-07)

No live Deepgram call was made during this work. The usage counter
(`worker/.usage_state.json`) was not reset or edited; it still reads 9.842 minutes, and the
five-minute test window is exhausted. Every result below is from simulated STT, the local mock,
or fake browser media.

## 1. Detector experiment: mask unresolved digit prefixes before release

**Change.** `Detector(mask_open_prefixes=True)` is now the default. A digit run that ends at the
newest committed word is masked provisionally at any length, because the next final result
may continue it. Closed runs of 3–6 digits stay provisional, as before. The general holdback
was not extended.

**Not claimed.** This doesn't guarantee protection against arbitrary pauses, other ways of
saying a number, or deliberate evasion. It closes one gap: a number whose first final result
ended on fewer than 3 digits.

### Property results, grouped (`tests/test_properties.py`, simulated STT)

| Group | Pass rule | closed (old) | open (new) |
|---|---|---|---|
| MASKING (m1–m5) | fails if identifying audio escapes | 5/9; **known failures:** m4 at 0, 100, 300, 800 ms holdback | 9/9 |
| LEAK REPORTING (l1, l2) | passes only if an escape is correctly recorded and nothing else is | 2/2 | 2/2 |
| FALSE POSITIVES (f1, f2) | complete ordinary-number phrases followed by more speech are untouched | 2/2 | 2/2 |
| INTEGRITY (i1) | contiguous release, nothing stuck after flush | 1/1 | 1/1 |

Known masking failures are reported separately from the passing instrumentation tests. In
closed mode, l1/l2 passing means the escapes are recorded correctly. The audio still escapes.

f1/f2 only cover a number phrase followed by more speech in the same final result. They don't
measure what the experiment costs. The seeded measurement below does.

Evidence (each run saved as a separate file; runs 1–2 untouched):
- `docs/evidence/pbt-run-3-mode-closed.txt`, `pbt-run-4-mode-open.txt`: first grouped runs.
- `pbt-run-5-long-utterances-before-trim-fix.txt`: open mode 7/14 after the timing strategy was
  widened. **l1 failed: a silent escape** (e.g. ten "zero" words in a single final).
- `pbt-run-6-mode-closed-after-trim-fix.txt` (10/14), `pbt-run-6-mode-open-after-trim-fix.txt` (14/14).

### Context-trim bug (found by the seeded measurement, fixed)

The detector trimmed its 8 s context window *before* detecting. A digit run in a long final
result could be cut so it no longer looked like a number, and it was released unmasked with
no leak recorded. Fix: detect first, then trim; `_trim_context` never cuts into a digit run.
Hypothesis didn't find this until its word timing was widened to produce longer
utterances (run 5).

### Leak accounting corrected

Escapes are now counted from audio that was actually released unmasked (`_unmasked` intervals),
not from the release frontier. The old rule reported false leaks when a provisional prefix had
already masked the audio. `miss:` means the whole span was already out; `leak:` means part was out
and the rest is masked.

### Tradeoff: seeded corpus (`tests/measure_prefix_tradeoff.py`, seed 20261107, 400 cases)

| Holdback | closed: phone escaped | closed: ordinary masked | open: phone escaped | open: ordinary masked |
|---|---|---|---|---|
| 0 ms | 83/400 | 25/400 | 0/400 | 140/400 (3.83% of audio) |
| 100 ms | 64/400 | 23/400 | 0/400 | 143/400 |
| 300 ms | 38/400 | 26/400 | 0/400 | 95/400 |
| 800 ms | 14/400 | 29/400 | 0/400 | 58/400 |
| 2500 ms | 0/400 | 21/400 | 0/400 | 45/400 (2.01% of audio) |

This is a generated mix, not a real-world rate. Read it carefully:

- At the **2.5 s production holdback, closed mode also escaped 0/400** on this corpus. So here,
  open mode's benefit shows only at shorter holdbacks (0–800 ms), or would show with pauses
  longer than the generator produces (word gaps up to 1.2 s). The earlier "recorded prefix leaks at
  2.5 s" finding (run 2, p5) doesn't reproduce under the corrected accounting and the current
  generator. Both changed in between, and which one accounts for it hasn't been isolated.
- The cost at 2.5 s is real in this corpus: open mode masks 45/400 ordinary-number utterances
  versus 21/400 in closed mode.
- Open mode is what would let the holdback shrink (lower latency) without phone escapes in
  this generated mix. That is its main case, and it is not yet measured on real speech. Before the trim fix, open mode still
escaped 2–10/400 silently (`docs/evidence/prefix-tradeoff-measurement-before-trim-fix.txt`).

**Author decision needed (tasks A5):** accept or decline the open-prefix false-positive cost.

## 2. Mock STT is now flagged as unredacted

The mock recognizes nothing, so with the mock every word passes. The worker now sends
`{"t":"hb","unredacted":true}` in its heartbeat in auto-commit mode or when `DEEPGRAM_URL`
points at a local host, and both callers show the red banner "⚠ RELAY TEST — audio is
unredacted". The worker logs "MOCK STT at … audio effectively UNREDACTED".

Related hardening: `REMOTE_TONE_TEST` is honoured only in the no-STT tone mode, and
`test_isolation.py` clears test-mode env vars. (One isolation failure turned out to be the tone
test leaking into a relay run: 440 Hz at RMS ≈ 4,200. A clean rerun passed 10/10.)

## 3. Listening-test diagnostics: where does speech stop?

**Client panel (per caller):**
- Mic state and live mic level.
- Sending packets/s (`getSenderStats().packetsSent`).
- Receiving kB/s (`getReceiverStats().bytesReceived`).
- Incoming level and element state.
- Two plain verdicts: "Sending: …" and "Hearing: …", each naming the first stage that stopped.

**Worker log (every 5 s per caller, content-free):**

```
stats [tag]: in=… (dBFS) released=… (dBFS, masked %) to_listener=… undelivered=…
| stt finals=… words=… interim=… eos=… | flags provisional discards max_unchecked
```

Reading it, in order:
1. Mic level flat or "Sending" says no packets → browser/mic capture (pick input, permission).
2. Worker `in=` frames at −90 dBFS → the browser is sending silence.
3. `in` healthy, `stt finals=0` → the recognizer isn't confirming, so audio is held (fail-closed).
4. `released` healthy but `masked %` near 100 → masking, not transport.
5. `undelivered` rising → the partner hasn't joined yet. Speech released before the partner
   joins is dropped, by design.
6. `to_listener` healthy, partner's "Hearing" says no bytes → playout transport.
7. Bytes arriving but element not playing → playback unlock / output device.

Verified (fake mic, mock STT, signal not audibility): `tools/e2e/diag-check.mjs` 14/14. Both
banners were shown, mic capturing, 50 packets/s sent, ~10 kB/s received, incoming level non-zero,
elements playing, and neither verdict named a stopped stage. A "Connected" label or incoming
bytes still doesn't prove anyone heard anything. Only the listener's ears do.

### Next listening test: two options (author's choice)

- **(a) Relay test, free.** `LIVEKIT_LOCAL_TEST_RELAY=1`; no STT, so audio is unredacted and the red
  banner shows. Tests mic → transport → release → playout with real voice. Use two devices or
  headphones to avoid one microphone hearing both callers.
- **(b) Authorized Deepgram run.** Needs a new authorized test window: a fresh, explicitly
  approved budget/window. The existing counter is not reset. Same panel and log lines locate
  where speech stops. Billable; awaits explicit authorization.

## 4. Other fixes in this pass

- `tests/test_stt_mock.py` now binds the mock to a free port (port 0). Two concurrent hook runs
  had collided on fixed port 8799 (2 `FAIL failed=test_stt_mock.py` entries in
  `.kiro/hook-runs.log`). After the fix, two concurrent runs both pass 5/5.
- The save hook now logs each firing (`tests/run_fast.py --from-hook` → `.kiro/hook-runs.log`).
- The local LiveKit dev secret was rotated after it was echoed into the session transcript by
  a shell-quoting error. It was never in any committed file; isolation 10/10 and diag-check
  14/14 pass on the new secret.

## Current results

| Suite | Result |
|---|---|
| `tests/run_fast.py` | redaction 18/18 (simulated), stt_mock 5/5 (mock), properties 14/14 (open mode, simulated) |
| `tests/test_isolation.py` | 10/10 (live local LiveKit) |
| `tools/e2e/diag-check.mjs` | 14/14 (fake mic, mock STT) |
