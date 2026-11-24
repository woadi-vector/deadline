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
- **End of speech never releases an unresolved number.** If the utterance ends on a provisional
  prefix, the early release stops just before it. The number then waits for the next final or
  for the normal holdback (tests R18–R20; live test 3).
- **End of speech is bounded.** An endpoint releases only up to that utterance's
  provider-confirmed end, never the current cursor. Later buffered speech stays held (test R14).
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
