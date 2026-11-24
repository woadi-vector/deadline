# Anonymous Call — Task Plan (Milestone 1)

> Implements `requirements.md` + `design.md`. Phased to match the brief's "Immediate order of work" and the approved implementation order: prove server-enforced isolation + failure hold first, **show test results, then** add buffered redaction, then measure and decide.
> Status legend: `[ ]` not started · `[~]` partly done · `[x]` done.
> Acceptance checks reference `requirements.md` (AC-#). Status notes cite the checkpoint or test that backs them. Last status review: 2026-11-07.

## Phase 0 — Project setup & provenance

- [x] **T0.1 Scaffold a fresh project.** Next.js + TypeScript client and a Python worker package. Record provenance (this brief is prior planning dated Oct 30 2026; no earlier code existed in this workspace). Choose and add an open-source license file.
  - Done: `client/`, `worker/`, MIT `LICENSE`, provenance in `README.md`. The worker uses the LiveKit Python RTC SDK directly; the Agents framework turned out to be unnecessary (see design §12).
- [ ] **T0.2 Secrets & no-billable-call guardrails.** `.env` + `.gitignore` for all keys; no secrets committed. Document that no paid service runs until credentials and a spending limit are supplied. Add a guard (pre-commit hook or CI check) that fails on committed secrets if feasible.
  - Done: gitignored env files; secret rotated after exposure; billable calls gated (steering `safety-invariants.md`); manual secret scan before the first commit (0 hits).
  - Not done: an automated pre-commit/CI secret guard.
- [x] **T0.3 Stand up self-hosted LiveKit for development.** Run the open-source LiveKit server locally (no cloud charges). Verify two browser clients can join a room and publish/subscribe tracks. (decision 2)
  - Done: native `livekit-server` v1.13.11 (Docker daemon unavailable); two-browser E2E (`tools/e2e/two-browser.mjs`).

## Phase 1 — Server-enforced isolation + failure hold (the gate)

- [x] **T1.1 Two-room token minter.** Mint short-TTL tokens: ingest caller = `canPublish=true, canSubscribe=false`; ingest worker = `canSubscribe=true`; playout caller = `canSubscribe=true, canPublish=false`; playout worker = `canPublish=true`. (FR-1, FR-3)
  - Done: `worker/tokens.py`, `client/lib/livekit.ts`. Later: unique identity per pick-up; worker playout data grant for the heartbeat only.
- [x] **T1.2 Worker bridge skeleton.** Worker joins both rooms; subscribes to `mic-A`/`mic-B` in ingest; publishes `out-A`/`out-B` to playout. Each caller hears only the partner; no self-echo. (FR-4)
  - Done: `worker/bridge.py`; isolation tests C, E.
- [x] **T1.3 Worker publisher-side permission on cleaned tracks.** Restrict playout so A subscribes only `out-A`, B only `out-B`. (FR-4)
  - Done: `_apply_permissions`; tests F1–F3.
- [x] **T1.4 Isolation attack tests — THE GATE.** Modified client: (a) attempts to subscribe to the partner's source track in ingest (expect reject); (b) attempts to publish a fake track in playout (expect reject); (c) test join, initial publication, reconnect, and track replacement for any momentary raw-audio exposure (none). (FR-3, AC-2)
  - Done: tests A, B, F1 (manual subscribe), F2 (reconnect), F3 (worker restart / output replacement), G (repeated reconnects), H (worker starts after callers). Passed before redaction began (`CHECKPOINT-phase1.md`).
  - Not separately tested: a caller replacing their own *mic* track mid-call.
- [x] **T1.5 Failure-hold mechanism.** Behind the release deadline → hold + reconnecting; max-hold watermark → stall + indicator, drop backlog; on recovery **discard stale buffered audio and resume from a fresh processing boundary**; no bypass to direct audio on any error path. (FR-7, refinement #6, AC-4)
  - Done: fail-closed by default (`_resolve_stt_mode`); tests D, R4, R5, R11.
- [x] **T1.6 Recovery/end states.** Usable states for mic-permission denial, network loss, hang-up; clean teardown revokes permissions and releases worker resources. (FR-8, AC-5)
  - Done: UI states for mic denial, reconnecting, ended, and "Operator unavailable" (E2E-verified for worker loss). Mic-permission denial is implemented but not covered by an automated test.
- [x] **T1.7 Report Phase 1 results to the user before adding redaction.** (implementation order)
  - Done: `CHECKPOINT-phase1.md`.

## Phase 2 — Buffered redaction pipeline (real speech detection)

- [x] **T2.1 Swappable STT interface.** Deepgram Nova-3 streaming backend behind the interface. **Disabled until credentials + spending cap are supplied.** Provide a local/offline stub so the buffer/watermark/replacement mechanics can be tested without billable calls. (FR-5, decision 1)
  - Done: `worker/stt.py` direct WebSocket client (replaced the plugin; design §12); `tests/mock_deepgram.py` local mock.
- [x] **T2.2 Holdback ring buffer + release scheduler.** Bounded per-track buffer, configurable holdback (start 2.5s). Release frames only via the gate. (FR-5, FR-9, NFR-1)
  - Done: `worker/redaction.py`; tests R3, R9.
- [x] **T2.3 Processing watermark.** Releasable frontier = committed STT result + detector run. Timer never releases unprocessed spans; interim revisions do not advance the frontier. Document interim-revision handling. (FR-9, refinement #5)
  - Done: provider-confirmed processed interval; detection runs before the boundary advances; bounded end-of-speech; tests R2, R12, R14, S2.
- [x] **T2.4 Sample-domain replacement.** Map word timestamps → sample ranges with measured padding; replace overlapping samples with telephone-band static (band-limited ~300–3400 Hz). Replace, not overlay. (FR-5, AC-3)
  - Done: `worker/audio.py`; test R7. Padding is configured (150 ms), not yet *measured* against real speech.
- [x] **T2.5 Initial detector rules.** Phone numbers (digits and numbers spoken as words), emails, explicit self-introductions. Document that contextual names/employers/evasion are a later phase and zero leaks is not claimed. (FR-6)
  - Done: `worker/detector.py`, plus provisional masking of partial digit prefixes; tests R6, R13, R15, R16.
- [ ] **T2.6 Enable real STT when authorized.** When credentials + spending cap are supplied: verify current Deepgram pricing/retention, enable the Deepgram backend, run the real pipeline. (decisions 1, C-1)
  - Done: pricing/retention verified; one authorized five-minute live run (both streams open, `mip_opt_out=true`, budget and window enforced; 9.842 min, est. $0.0758).
  - Open: conversation audio was not heard in that run; cause not yet determined (`CHECKPOINT-audio-playback.md`).

## Phase 3 — Test suite (scripted, honest)

- [ ] **T3.1 Scripted identifier tests.** Numbers spoken as words; an identifier crossing chunk boundaries; recognition revisions (interim→committed correction); false positives such as age, height, and dog count. (AC-3, AC-6)
  - Done (simulated STT): numbers as words, chunk crossing, revisions (R1, R2, R8).
  - Done (property-based, simulated STT): false positives for age, height, pet count, and clock times (`tests/test_properties.py` p4, p7). These found and drove the fix of an "I'm forty" false positive.
  - Open: not yet run against live STT.
- [ ] **T3.2 Failure-mode tests.** Inject detector timeout, recognizer failure, worker disconnect, and queue overflow; assert each causes a hold (with discard-and-resume), never a bypass. (AC-4)
  - Done: queue overflow and timeout (R4, R5), worker disconnect (D, E2E crash test), budget/time exhaustion (S4, S5).
  - Done (2026-11-07): mock STT is treated as unredacted (heartbeat flag + red banner) rather than as a working redaction path.
  - Open: recognizer failure (unexpected provider close) is implemented as fail-closed but has no dedicated test.
- [x] **T3.3 Detector regression test command + hook.** Land a real, runnable regression test command for the detector. **Only after it exists**, add a Kiro hook that runs detector regression tests. (C-6)
  - Done: `tests/run_fast.py`; `.kiro/hooks/worker-fast-tests-on-save.json`. Each firing is logged to `.kiro/hook-runs.log`; observed firing on agent edits of `worker/bridge.py`. A firing on the author's own editor save has not been observed yet.
- [x] **T3.4 Track-isolation re-test after redaction.** Re-run the T1.4 attack test with the full redaction pipeline in place. (AC-1, AC-2)
  - Done: isolation suite re-run after every pipeline change (10/10). Relay tests use explicit auto-commit; isolation does not depend on the STT mode.

## Phase 4 — Measurement & honest write-up (decide before expanding scope)

- [ ] **T4.1 Instrumentation.** Log (in memory only) end-to-end one-way latency in **each direction** (including processing and network), recognition finalization time, masked-span coverage, false-positive rate. No persistence. (NFR-1)
  - Done: content-free per-caller stats (frames, dBFS, STT counts, flags, discards, max unchecked).
  - Open: one-way latency per direction and finalization time are not measured yet.
- [ ] **T4.2 Verify no-persistence settings.** Check and document LiveKit recording/Egress off, Deepgram retention/"train on data" off, agent debug logging not dumping PCM/transcripts. (NFR-2)
  - Done: no Egress configured; `mip_opt_out=true` on every connection (code + mock enforcement); logs content-free.
  - Open: confirm `mip_opt_out` in the Deepgram console usage log.
- [ ] **T4.3 Natural-conversation test.** Two consenting adults converse naturally; measure conversational usability and report misses and latency honestly. Scripted results are not evidence of production safety. (AC-7, NFR-1)
  - Attempted once; no conversation audio was heard, so no measurements yet. Note: the tester used one machine with one microphone for both callers.
  - Test 2 authorized (2026-11-07): one more five-minute window inside the $1 cumulative estimate (`LIVE-TEST-2-runsheet.md`). Prepared: named window `listen-2` (usage preserved; S6), worker hold-delay and `mask:` events in the logs, a "Mute my mic" listener mode, and a no-network preflight (`tools/live/`). Not yet run.
- [ ] **T4.4 Decision report.** Summarize whether latency and masking support the product before expanding scope; record the minimum usable buffer and the coverage/latency tradeoff.

## Added during the build (not in the original plan)

- [x] **A1 Operator presence.** Token route refuses when no worker is present; worker heartbeat; "Operator unavailable" instead of endless ringing (`CHECKPOINT-live-connect-fix.md`).
- [x] **A2 Shared, persistent usage budget + test window.** One limiter per process, persisted across restarts; exhaustion stops active streams (S3–S5).
- [x] **A3 Audio playback diagnostics.** Test tone, ringtone, playback unlock, output picker, tone-test mode; author confirmed all three audible (`CHECKPOINT-audio-playback.md`).
- [x] **A4 Property-based tests.** `tests/test_properties.py` (Hypothesis 6.170.15) against the detector and pipeline. The first run (8 properties) failed 6 of 8 and found three detector bugs: joined digit groups ("555-0100") never flagged (a silent leak), email local parts losing their first token, and "I'm forty" masked as a name. All fixed; 8/8 passed. Evidence: `docs/evidence/pbt-run-1-before-fixes.txt`, `pbt-run-2-after-fixes.txt`. Included in the save hook via `tests/run_fast.py`.
  - Regrouped (2026-11-07) into 14 properties: MASKING (fails if identifying audio escapes), LEAK REPORTING (passes only if an escape is correctly recorded), FALSE POSITIVES, INTEGRITY; `--mode=open|closed`. Runs 3–6 saved separately (`CHECKPOINT-prefix-and-diagnostics.md`). Closed mode: known masking failures m4 at 0–800 ms holdback. Open mode: 14/14.
  - Found a silent context-trim escape on long final results (run 5); fixed.
- [ ] **A5 Decide on slow, long numbers.** Experiment implemented: unresolved digit prefixes are masked before release (`mask_open_prefixes=True`, default); the holdback is unchanged. Seeded measurement (400 cases per holdback): phone escapes are 0/400 in open mode at every holdback, versus 14–83/400 in closed mode at 0–800 ms (0/400 for both at 2.5 s). The cost: at 2.5 s, open mode masks 45/400 ordinary-number utterances versus 21/400 in closed mode. Simulated STT; not a guarantee against pauses or evasion.
  - Note: at 2.5 s, closed mode also escapes 0/400 in this corpus, so open mode's benefit appears only at shorter holdbacks or longer pauses than generated. The run-2 "leaks at 2.5 s" don't reproduce under the corrected accounting and current generator; which change explains it hasn't been isolated.
  - Live test 3 (2026-11-23): static over every number, including harmless ones. No digits of the phone numbers were heard. The worker never logged `mask:phone`, so the phone numbers were caught only by the prefix rule. Cause of the false positives: end-of-speech released a number while it was still unresolved.
  - Author chose option (a): end of speech no longer releases an unresolved trailing number (R18–R20). Verified offline only.
  - Live test 4 (2026-11-23, digit-pattern diagnostic on): pets and money now clear; "twenty eight" still static, because Deepgram split it into 2 + 1 digits across an utterance boundary, triggering the 3–6 digit rule. Deepgram emits one-digit tokens; phone numbers mostly showed under 7 counted digits. `leak:email` and `leak:intro` were logged.
  - Author's test-4 report: phone numbers and "Juniper" fully masked; **email local part heard** ("cedar dot test"); "nine thirty" likely static.
  - Fix (author chose (a) + (d), 2026-11-23): end of speech never bypasses the holdback, and the email local part covers spoken separators. The leak reproduces offline on the old code (R21 fails) and passes on the new code (R12, R20–R24; properties 14/14; isolation 10/10). Fixed-buffer limitation documented (design §10, R23). Compound-number false positives accepted for now (option d).
  - Live test 5 (2026-11-23): email without a pause masked; phone numbers and name masked; worker hold about 3.2–3.5 s. **The email with a 4 s pause was heard in full with no email event: a silent detector miss**, likely a recognizer format the detector doesn't parse (unconfirmed). "Forty five" now also splits 40 | 5 (accepted false positive).
  - Fix (f) + diagnostic (e), 2026-11-23: joined/mixed/"@" email forms recognized across utterances (recognition suite 22/22, 5 fail on the old detector); audio-protection R25–R28 kept separate; opt-in email-format diagnostic verified on the mock. Offline/mock only.
  - Live test 6 (2026-11-24, closed as recorded): every email came through as separate words (no "@" or joined forms). Pause lines leaked their start, recorded as `leak:email`, with the rest masked; author heard "cedar" then static. Which line, and the other individual outcomes, are unconfirmed. The joined-form hypothesis for test 5 isn't supported; that miss remains unexplained.
  - Open: test 5's unexplained email miss; phone numbers recognized with missing digits.
- [x] **A6 Listening-test diagnostics.** Client panel: mic level, packets sent/s, bytes received/s, element state, and "Sending/Hearing" verdicts naming the first stopped stage. Worker: content-free 5 s stats per caller (in/released dBFS, masked %, to_listener, undelivered, STT finals/words, discards). Mock STT and auto-commit modes report `unredacted` in the heartbeat and show the red relay banner. Verified: `tools/e2e/diag-check.mjs` 14/14 (fake mic, mock STT; signal, not audibility).

## Notes

- No raw-audio recording, transcript logging, or persistence at any phase (NFR-2).
- The 2.5s starting buffer (T2.2) is a measurement starting point; Phase 4 tunes it and reports.
- Contextual names/employers/evasion detection and cross-call clue handling are explicitly deferred past this milestone.
