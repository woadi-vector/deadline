# Phase 2 Checkpoint — buffered redaction pipeline (local tests only)

Status: **redaction pipeline implemented and tested with simulated-STT fixtures; isolation
extended and verified live. No external STT calls made. Identity redaction is still NOT
active end-to-end (Deepgram disabled).**

## Security: secret rotation

The exposed LiveKit dev secret was rotated. The replacement secret was written only to the
gitignored files (`.env`, `worker/.env`, `client/.env.local`, `livekit.local.yaml`) and is not
printed in this checkpoint, responses, or run commands. The local server was restarted so any
tokens signed with the old secret no longer validate.

## What was implemented (worker/)

- `stt.py` — swappable STT interface (`Word`, `STTResult`, `STT` protocol). `DeepgramSTT` is a
  guarded stub that raises unless `DEEPGRAM_API_KEY` and `STT_SPENDING_CAP_USD > 0` are set. No
  external calls are made.
- `detector.py` — initial detector for direct phone numbers (digit runs and numbers spoken as
  words, >=7 digits), emails ("name at host dot tld" / literal "@"), and explicit
  self-introductions ("my name is X", "I'm X", "call me X"). Narrow and honest: no contextual
  names/employers, no evasion, no zero-leak claim.
- `audio.py` — `telephone_static()`: deterministic band-limited noise (~300-3400 Hz) for
  sample-domain replacement.
- `redaction.py` — `RedactionPipeline`: bounded ring buffer; a **completed-detection watermark**
  (committed STT results advance it; interim revisions do **not**); release only when
  `end <= watermark - holdback` (a timer never releases unprocessed audio); sample-domain
  overwrite of flagged spans with telephone-band static + padding (replace, not overlay);
  failure/queue-overflow discards the unchecked backlog and resumes from a fresh boundary;
  late revisions after release are recorded as honest `miss:` events.
- `bridge.py` — each source track now runs through `RedactionPipeline`. With Deepgram disabled
  the pipeline runs in **auto-commit (no real STT)** mode: the watermark tracks the input, so
  audio relays unredacted after the holdback — this exercises the real buffer/release/failure
  code path but performs no redaction. Live redaction requires Deepgram.

## Test results

### Live isolation + relay (real rtc, against the local server) — 8/8, exit 0

```
PASS A  attacker cannot subscribe to partner raw mic (canSubscribe=false)
PASS B  caller cannot publish in playout (canPublish=false)
PASS C  both callers receive processed audio only via the worker (1 track each)
PASS D  worker failure holds (no bypass) then resumes from fresh boundary (hold_delta=0, resume)
PASS E  relay passes identifiable audio; each caller hears only the partner (A=660Hz, B=440Hz)
PASS F1 caller cannot receive own reflected output (manual subscribe)        m660>>m440 (~4000x)
PASS F2 after reconnect, caller still hears only the partner
PASS F3 after worker restart (new output tracks), caller still hears only the partner
```
F is the Phase-2 extension: A publishes 440 Hz (its own), B publishes 660 Hz (partner). A
explicitly requests every worker output (set_subscribed) yet hears only 660 Hz, never its own
440 Hz — across manual subscribe, reconnect, and worker restart (track replacement).

### Simulated-STT redaction fixtures (deterministic transcripts) — 8/8, exit 0  [SIMULATED]

```
PASS R1  identifier crossing chunks is split and replaced per frame
PASS R2  interim revision does not release; full number caught on commit
PASS R3  delayed results gate release; audio held behind watermark+holdback
PASS R3b late revision after release is reported as an honest miss
PASS R4  timeout/overflow discards backlog and resumes from a fresh boundary
PASS R5  burst/queue overflow triggers hold and discards backlog
PASS R6  detector flags phone, email, and self-introduction spans
PASS R7  padding widens span; replacement overwrites original (not overlay)
```

## What passes / what is simulated / what needs live STT

- **Passes (live):** server-enforced two-room isolation; relay of identifiable audio through the
  worker; each caller hears only the partner; callers cannot receive their own reflected output
  (incl. reconnect/track replacement); failure hold on worker disconnect (no bypass, resume).
- **Simulated only (does NOT prove real recognition):** the redaction pipeline's
  buffer/watermark/replacement/failure logic, tested with deterministic transcript fixtures
  (chunk boundaries, revisions, delayed results, detector timeouts, queue overflow, padding,
  detector rules). These verify the *logic*, not real speech-recognition accuracy, latency, or
  coverage.
- **Requires live STT testing (Deepgram, disabled):** real recognition on natural speech; actual
  recognition-finalization latency; real masked-span coverage and false-positive rates on spoken
  identifiers (numbers as words, etc.); end-to-end redaction through the live bridge with real
  STT; telephone-band static audibility; STT provider retention/"train on data" verification.
  `DeepgramSTT` is a guarded stub; its live wiring (livekit-plugins-deepgram) and pricing/retention
  verification are pending credentials + a spending cap.

## Exact run commands (Windows / PowerShell) — secret read from file, never printed

```pwsh
# local server (already running after rotation)
.\bin\livekit-server.exe --config livekit.local.yaml --node-ip 127.0.0.1

# live isolation + relay + own-output tests (A-F)
$env:LIVEKIT_URL='ws://localhost:7880'; $env:LIVEKIT_API_KEY='devkey'
$env:LIVEKIT_API_SECRET = (Select-String -Path worker/.env -Pattern '^LIVEKIT_API_SECRET=' | ForEach-Object { ($_ -split '=',2)[1] })
worker\.venv\Scripts\python.exe tests\test_isolation.py

# simulated-STT redaction fixtures (R1-R7) — no server needed
worker\.venv\Scripts\python.exe tests\test_redaction.py
```

## Changed / created files this phase

- New: `worker/stt.py`, `worker/detector.py`, `worker/audio.py`, `worker/redaction.py`,
  `tests/test_redaction.py`, this `CHECKPOINT-phase2.md`
- Updated: `worker/bridge.py` (pipeline-driven relay; Deepgram disabled → auto-commit),
  `tests/test_isolation.py` (added test F: own-output denial across reconnect/restart)
- Rotated (gitignored, secret not printed): `.env`, `worker/.env`, `client/.env.local`, `livekit.local.yaml`

## Known limitations

- End-to-end relay is unredacted (auto-commit/NoopSTT) because Deepgram is disabled. Redaction
  logic is verified by simulated fixtures only.
- Detector is narrow (direct numbers/emails/self-intros); no contextual names/employers, no
  evasion, no cross-call clues; no zero-leak claim.
- False-positive handling (age, height, dog count) and natural-speech scripted tests are Phase 3.
- The UI technical-test banner ("Technical test — identity redaction is not implemented.") is retained.

## Next task

Phase 3 — scripted detector tests (numbers spoken as words, an identifier crossing chunks,
recognition revisions, and false positives such as age/height/dog count). These are gated on
live STT: with Deepgram still disabled, they run against the deterministic fixtures; the real
versions require credentials + a spending cap. Alternatively, supply credentials + cap to wire
Deepgram and run the live end-to-end redaction + measurement (Phase 4).
