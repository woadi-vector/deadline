---
inclusion: fileMatch
fileMatchPattern: "worker/**/*.py"
---

# Worker / redaction pipeline rules

Loaded when working on files under `worker/`.

- **Diagnostics are content-free.** Logs and pipeline events may contain counts, audio levels
  (dBFS), span *kinds* (`leak:phone`, `miss:email`), and identity prefixes only. Never log
  transcript text, word timestamps, raw audio, or exception text that could contain them.
- **Detect before advancing.** In `RedactionPipeline.push_result`, run detection on newly
  committed words before moving the checked boundary. Silent final results advance the
  boundary through `processed_end`.
- **Digit-pattern diagnostic is opt-in and lengths-only.** `DIGIT_SHAPE_LOG=1` (author-authorized
  2026-11-23) may log digit *group lengths*, rounded timing, and event order
  (`worker/digit_shape.py`). Never the digits, word text, or audio. Off by default.
  `tests/test_digit_shape.py` guards this.
- **End of speech never bypasses the holdback** (author decision 2026-11-23). Every release
  waits until the watermark is a full holdback past it; end of speech releases nothing early.
  The early-release shortcut let an email's local part out before "at" arrived (live test 4;
  tests R12, R21, R22). Don't reintroduce it to cut delay.
- **No `leak:` event is not evidence of safety.** Leak accounting only covers identifiers the
  detector recognized. An identifier it never recognizes escapes with no event at all (live
  test 5: a paused email was heard in full and logged nothing). Never report "no leaks" from
  an absence of events. Only the listener's report, or a known script checked against
  recognition, shows what escaped.
- **Email-format diagnostic is opt-in and marker-only.** `EMAIL_SHAPE_LOG=1` (author-authorized
  2026-11-23) may log format markers (`A D T @ . t _`), rounded timing, and event order
  (`worker/email_shape.py`). Never token text, addresses, transcripts, or audio. Off by default.
  `tests/test_email_shape.py` guards this.
- **Keep recognition tests separate from audio-protection tests.** `tests/test_email_detection.py`
  checks what the detector flags. `tests/test_redaction.py` checks what audio was released.
  A late recognition can't recover audio already released; the still-buffered remainder must
  be masked (R26, R27).
- **Don't overstate the buffer.** A fixed holdback reduces exposure but can't guarantee
  protection across longer pauses. An identifier completed by a final more than one
  holdback after its first word can escape; it must be recorded as `leak:`/`miss:`, never
  silently (test R23).
- **Partial identifiers are masked.** Provisional digit prefixes are masked on release. Any
  overlap between a detected span and already-released audio is recorded as `leak:<kind>`
  (partial) or `miss:<kind>` (full).
- **One reader per source track.** Key readers by track SID; never start two for the same
  caller (test H).
- **One shared usage limiter per process** (`stt.get_limiter()`); usage counts audio actually
  sent and persists across restarts. Exhaustion stops active streams, not just new ones.
- After changing worker code, run the fast suites (the save hook does this automatically):
  `worker\.venv\Scripts\python.exe tests\run_fast.py`. Run `tests\test_isolation.py` (needs the
  local LiveKit server) when bridge or token code changes.
