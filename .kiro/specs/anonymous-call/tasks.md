# Anonymous Call — Task Plan (Milestone 1)

> Implements `requirements.md` + `design.md`. Phased to match the brief's "Immediate order of work" and the approved implementation order: prove server-enforced isolation + failure hold first, **show test results, then** add buffered redaction, then measure and decide.
> Status legend: `[ ]` not started · `[~]` in progress · `[x]` done.
> Acceptance checks reference `requirements.md` (AC-#).

## Phase 0 — Project setup & provenance

- [ ] **T0.1 Scaffold a fresh project.** Next.js + TypeScript client and a Python worker package (LiveKit Agents). Record provenance (this brief is prior planning dated Oct 30 2026; no earlier code existed in this workspace). Choose and add an open-source license file.
- [ ] **T0.2 Secrets & no-billable-call guardrails.** `.env` + `.gitignore` for all keys; no secrets committed. Document that no paid service runs until credentials and a spending limit are supplied. Add a guard (pre-commit hook or CI check) that fails on committed secrets if feasible.
- [ ] **T0.3 Stand up self-hosted LiveKit for development.** Run the open-source LiveKit server locally (no cloud charges). Verify two browser clients can join a room and publish/subscribe tracks. (decision 2)

## Phase 1 — Server-enforced isolation + failure hold (the gate)

- [ ] **T1.1 Two-room token minter.** Mint short-TTL tokens: ingest caller = `canPublish=true, canSubscribe=false`; ingest worker = `canSubscribe=true`; playout caller = `canSubscribe=true, canPublish=false`; playout worker = `canPublish=true`. (FR-1, FR-3)
- [ ] **T1.2 Worker bridge skeleton.** Worker joins both rooms; subscribes to `mic-A`/`mic-B` in ingest; pass-through publishes `out-A`/`out-B` to playout (no redaction yet). Each caller hears only the partner; no self-echo. (FR-4)
- [ ] **T1.3 Worker publisher-side permission on cleaned tracks.** Restrict playout so A subscribes only `out-A`, B only `out-B`. (FR-4)
- [ ] **T1.4 Isolation attack tests — THE GATE.** Modified client: (a) attempts to subscribe to the partner's source track in ingest (expect reject); (b) attempts to publish a fake track in playout (expect reject); (c) test join, initial publication, reconnect, and track replacement for any momentary raw-audio exposure (none). (FR-3, AC-2) — **Do not proceed to redaction until this passes.**
- [ ] **T1.5 Failure-hold mechanism (pass-through).** Behind the release deadline → hold + reconnecting; max-hold watermark → stall + indicator, drop backlog; on recovery **discard stale buffered audio and resume from a fresh processing boundary**; no bypass to direct audio on any error path. (FR-7, refinement #6, AC-4)
- [ ] **T1.6 Recovery/end states.** Usable states for mic-permission denial, network loss, hang-up; clean teardown revokes permissions and releases worker resources. (FR-8, AC-5)
- [ ] **T1.7 Report Phase 1 results to the user before adding redaction.** (implementation order)

## Phase 2 — Buffered redaction pipeline (real speech detection)

- [ ] **T2.1 Swappable STT interface.** Deepgram Nova-3 streaming backend behind the interface. **Disabled until credentials + spending cap are supplied.** Provide a local/offline STT stub or recorded fixture so the buffer/watermark/replacement mechanics can be developed and tested without billable calls. (FR-5, decision 1)
- [ ] **T2.2 Holdback ring buffer + release scheduler.** Bounded per-track buffer, configurable holdback (start 2.5s). Release frames only via the gate (≤ watermark AND held ≥ buffer). (FR-5, FR-9, NFR-1)
- [ ] **T2.3 Processing watermark.** Releasable frontier = committed STT result + detector run. Timer never releases unprocessed spans; interim revisions do not advance the frontier. Document interim-revision handling. (FR-9, refinement #5)
- [ ] **T2.4 Sample-domain replacement.** Map word timestamps → sample ranges with measured padding; replace overlapping samples with telephone-band static (band-limited ~300–3400 Hz). Replace, not overlay. (FR-5, AC-3)
- [ ] **T2.5 Initial detector rules.** Phone numbers (digits and numbers spoken as words), emails, explicit self-introductions. Document that contextual names/employers/evasion are a later phase and zero leaks is not claimed. (FR-6)
- [ ] **T2.6 Enable real STT when authorized.** When credentials + spending cap are supplied: verify current Deepgram pricing/retention, enable the Deepgram backend, run the real pipeline. (decisions 1, C-1)

## Phase 3 — Test suite (scripted, honest)

- [ ] **T3.1 Scripted identifier tests.** Numbers spoken as words; an identifier crossing chunk boundaries; recognition revisions (interim→committed correction); false positives such as age, height, and dog count. (AC-3, AC-6) — runs against the offline stub until real STT is authorized, then against Deepgram.
- [ ] **T3.2 Failure-mode tests.** Inject detector timeout, recognizer failure, worker disconnect, and queue overflow; assert each causes a hold (with discard-and-resume), never a bypass. (AC-4)
- [ ] **T3.3 Detector regression test command + hook.** Land a real, runnable regression test command for the detector. **Only after it exists**, add a Kiro hook (PostTaskExec or file-save matcher) that runs detector regression tests. (C-6)
- [ ] **T3.4 Track-isolation re-test after redaction.** Re-run the T1.4 attack test with the full redaction pipeline in place. (AC-1, AC-2)

## Phase 4 — Measurement & honest write-up (decide before expanding scope)

- [ ] **T4.1 Instrumentation.** Log (in memory only) end-to-end one-way latency in **each direction** (including processing and network), recognition finalization time, masked-span coverage, false-positive rate. No persistence. (NFR-1)
- [ ] **T4.2 Verify no-persistence settings.** Check and document LiveKit recording/Egress off, Deepgram retention/"train on data" off, agent debug logging not dumping PCM/transcripts. (NFR-2)
- [ ] **T4.3 Natural-conversation test.** Two consenting adults converse naturally; measure conversational usability and report misses and latency honestly. Scripted results are not evidence of production safety. (AC-7, NFR-1)
- [ ] **T4.4 Decision report.** Summarize whether latency and masking support the product before expanding scope; record the minimum usable buffer and the coverage/latency tradeoff. (Brief: decide whether latency and masking support the product before expanding scope.)

## Notes

- No raw-audio recording, transcript logging, or persistence at any phase (NFR-2).
- The 2.5s starting buffer (T2.2) is a measurement starting point; Phase 4 tunes it and reports.
- External STT stays disabled until credentials + spending cap are supplied; develop redaction mechanics against the offline stub meanwhile (T2.1).
- Contextual names/employers/evasion detection and cross-call clue handling are explicitly deferred past this milestone.
- Implementation is phased; Phase 1 (isolation + failure hold) must pass its gate and be shown before redaction is added.
