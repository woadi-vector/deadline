# Kiro usage ledger (evidence-only)

Purpose: a factual record of which Kiro features this project actually used, with the files
that prove it. Something goes in "Used" only if the repo contains evidence. Updated whenever
a feature is added. Last audited: 2026-11-07 (second pass).

## Status by judging category

| Category | Status | Evidence |
|---|---|---|
| Surface (IDE / CLI / Web) | **Kiro IDE on Windows** (author-stated) | Session metadata: one Vibe chat session in Autopilot mode. No CLI or Web usage is recorded in the repo. |
| Crew | Not used | — |
| Custom agents | Not used | No `.kiro/agents/`. |
| Hooks | **Used**: firing observed and logged | `.kiro/hooks/worker-fast-tests-on-save.json`, `.kiro/hook-runs.log` (see below) |
| Specs | **Used**: spec-driven development in a Vibe session (not the guided Spec workflow) | `.kiro/specs/anonymous-call/` (built); `.kiro/specs/return-call/` (prototype built locally, verified on the mock) (see below) |
| Steering | **Used** | `.kiro/steering/`: 3 files, observed loaded into the agent's context (see below) |
| MCP | Not used (deferred by the author) | No workspace or user `mcp.json`. |
| Property-based testing | **Used**: found 4 real bugs, 2 of them silent leaks | `tests/test_properties.py`, `docs/evidence/pbt-run-*.txt` (see below) |
| Powers | Not used | None installed. |

## Specs (used)

- `requirements.md`, `design.md`, `tasks.md` were drafted for milestone 1. The author reviewed
  the requirements and approved them with six written refinements before implementation began
  (the user-approved decisions are recorded in `requirements.md` §7).
- Phase gates came from the spec: isolation and failure-hold had to pass, and results had to be
  shown, before redaction was added.
- Checkpoints record each phase's results, commands, and limitations:
  `CHECKPOINT-phase1.md`, `-phase2.md`, `-phase2h.md`, `-phase3-deepgram.md`,
  `-eos-correction.md`, `-live-connect-fix.md`, plus `PREFLIGHT-live-test.md`.
- Spec kept in sync (2026-11-07): `tasks.md` has a per-task status with evidence (done,
  partly done, open) plus tasks added during the build; `design.md` §12 records each change
  since the initial design and why.
- **How the spec was produced (checked against session evidence, 2026-11-07).** The author's
  first instruction asked for spec-driven development. The session metadata records
  `"agentMode": "vibe"`, `"specPlanEnabled": false`, `"autopilot": true`. The session log has no
  spec-task execution entries. So the spec files were written by the agent in a Vibe/Autopilot
  chat session, with the author reviewing and approving each stage in chat. This is
  spec-driven development, **not** Kiro's guided Spec session workflow, and shouldn't be
  described as such.

## Steering (used)

Added 2026-11-07. Each file records rules this project already followed during the build;
none are aspirational.

| File | Inclusion | Content |
|---|---|---|
| `.kiro/steering/safety-invariants.md` | always | Fail-closed audio, unredacted relay only behind an explicit flag, token-grant isolation, no secrets printed, no billable calls without authorization, never reset the usage counter, honest claims |
| `.kiro/steering/worker-pipeline.md` | fileMatch `worker/**/*.py` | Content-free diagnostics, detect before advancing, bounded end-of-speech (never releasing an unresolved number), partial-identifier masking, one reader per track, shared limiter, which tests to run |
| `.kiro/steering/kiro-usage-ledger.md` | always | Keep this ledger current and tell the author when a Kiro feature is added |

Evidence it is consulted: right after the files were created, Kiro injected all three into
the agent's context as workspace rules during the same session. The ledger rule triggered the
update to this file.

## Hooks (used)

- `.kiro/hooks/worker-fast-tests-on-save.json`: trigger `PostFileSave`, matcher
  `worker[\\/].*\.py$`, command `worker\.venv\Scripts\python.exe tests\run_fast.py --from-hook`,
  timeout 180 s.
- `tests/run_fast.py` runs the simulated redaction fixtures, the mock-Deepgram adapter tests,
  and the property-based tests. It strips Deepgram credentials from its environment, so the hook
  can't make an external or billable call.
- **Firing verified.** With `--from-hook`, each run appends one content-free line (time,
  file, pass/fail, failed suites) to `.kiro/hook-runs.log`. Only the hook command passes
  `--from-hook`. The logging test redirects to a temp file via `HOOK_LOG_PATH`, and `--from-hook`
  was never run by hand against the real log, so each line comes from a hook firing. As of the second pass it has 30 entries, all
  on saves of `worker/bridge.py`, `worker/stt.py`, and `worker/redaction.py` made by agent edits.
- **Tracked and sanitized.** `.gitignore` excludes `*.log` but re-includes this file
  (`!.kiro/hook-runs.log`); `git ls-files` confirms it is tracked. The logger now writes only
  repo-relative paths. The existing entries were sanitized in place (absolute path prefix →
  repo-relative; nothing else changed). Commit `a66213c` in history still has the absolute
  paths, which include the local Windows user name. Removing them would mean rewriting
  pushed history, so that's left to the author.
- **Broken intermediate states caught.** During the second pass, 7 hook runs failed while
  multi-step edits were half-applied (a parameter used before it was added in `stt.py`;
  attributes referenced before they were initialized in `redaction.py`). Each cleared when the edit was
  completed.
- **Not yet observed:** a firing on the author's own editor save.
- **The hook caught real flakiness.** 2 of the 9 runs failed on `test_stt_mock.py`. Two firings ran
  concurrently and collided on the mock's fixed port 8799. Fixed: the mock now binds a free port
  (port 0). Two concurrent runs then both passed 5/5.

## Property-based testing (used)

Added 2026-11-07. `tests/test_properties.py` uses Hypothesis 6.170.15 (pinned in
`worker/requirements-dev.txt`). It started with 8 properties and now has 14 in four groups
(see below), taking about 23 s. It is part of `tests/run_fast.py`, so the save hook runs it.

- **Generated inputs:** phone numbers as digit words, numerals, groups, or hyphen/dot-joined
  tokens; emails with word, word+digits, or spelled local parts; self-introductions; harmless
  phrases (age, height, pet count, times); random filler, word timing, pauses, splits into
  final results, result delays, frame sizes, holdbacks.
- **Properties:** phone/email/intro recall; no false positives on harmless phrases; pipeline
  accountability (a released identifier sample is masked or the leak is recorded, never
  silent); no leak with a holdback longer than the utterance; harmless audio untouched;
  contiguous release with nothing stuck after the final flush.
  *Caveat (2026-11-23):* "never silent" holds only for identifier forms the generator produces
  and the detector recognizes. In a live call, an identifier the detector doesn't recognize
  escapes with no event at all (live test 5). A missing `leak:` event doesn't establish that
  nothing escaped.
- **Run 1 (before fixes): 2/8 passed.** Shrunk counterexamples
  (`docs/evidence/pbt-run-1-before-fixes.txt`):
  1. `['000-0000']` — joined digit groups never counted: a **silent leak** (p1, p5, p6).
  2. `['cedar', '1', 'at', 'example', 'dot', 'com']` — the email span started at `1`, so the
     name was released (p2).
  3. `["i'm", 'forty']` — an age masked as a self-introduction (p4, p7). This is one of the
     spec's own false-positive examples, and the earlier fixtures never covered it.
- **Fix:** `worker/detector.py`. **Run 2 (after): 8/8 passed**
  (`docs/evidence/pbt-run-2-after-fixes.txt`). All other suites still pass (redaction 18/18,
  mock 5/5, isolation 10/10).
- **Open finding (run 2):** some generated cases recorded a prefix leak at the 2.5 s holdback
  (7/49): slowly spoken long numbers whose first final has fewer than 3 digits. That led to
  the experiment below.

### Grouped properties and the open-prefix experiment (2026-11-07)

The suite now has 14 properties in four groups, reported separately so that a passing
instrumentation test can't hide a masking failure:

| Group | Pass rule | closed mode (old detector) | open mode (experiment, default) |
|---|---|---|---|
| MASKING m1–m5 | fails if identifying audio escapes | 5/9, **known failures** m4 at 0/100/300/800 ms | 9/9 |
| LEAK REPORTING l1–l2 | passes only if an escape is correctly recorded | 2/2 | 2/2 |
| FALSE POSITIVES f1–f2 | complete ordinary-number phrases untouched | 2/2 | 2/2 |
| INTEGRITY i1 | contiguous release, final flush | 1/1 | 1/1 |

- Evidence (runs 1–2 kept untouched, each new run saved separately): `pbt-run-3-mode-closed.txt`,
  `pbt-run-4-mode-open.txt`, `pbt-run-5-long-utterances-before-trim-fix.txt` (open 7/14, **l1
  failed with a silent escape**), `pbt-run-6-mode-closed-after-trim-fix.txt` (10/14),
  `pbt-run-6-mode-open-after-trim-fix.txt` (14/14).
- **Bug 4 (silent escape): found by Kiro's seeded measurement, not by Hypothesis at first.**
  Before the trim fix, `tests/measure_prefix_tradeoff.py` still showed 2–10/400 open-mode escapes
  that weren't recorded. The cause was that the detector trimmed its 8 s context before detecting, cutting
  digit runs in long final results. Hypothesis reproduced it only after its word-timing strategy
  was widened (run 5). Fixed: detect before trimming; never trim inside a digit run.
- **Rates come from a seeded corpus, not Hypothesis** (Hypothesis biases toward edge cases).
  Seed 20261107, 400 cases per holdback (`docs/evidence/prefix-tradeoff-measurement.txt`):
  open mode had 0/400 phone escapes at every holdback, versus 14–83/400 for closed mode at 0–800 ms.
  At the 2.5 s production holdback, closed mode was also 0/400. The cost: open mode masked
  45/400 ordinary-number utterances at 2.5 s versus 21/400 (140/400 at 0 ms).
- Not claimed: protection against arbitrary pauses, other phrasings, or evasion. The open-prefix
  false-positive cost awaits the author's decision (tasks A5).
- **Scope:** simulated STT. These properties test the detector and pipeline logic across a
  wide input distribution. They do not measure real recognition accuracy, and leak counts are
  a generated mix, not a real-world rate.
- **Attribution:** Kiro found all four bugs and the open finding by writing and running these
  tests and the seeded measurement. The author asked for property-based testing and, after
  review, specified the open-prefix experiment, the split between masking and leak-reporting
  properties, and the ordinary-number tradeoff measurement. The specific bugs weren't known
  beforehand.

## Agent capabilities used during the build (generic, not a judged feature category)

- Web search/fetch to verify current provider facts before coding: LiveKit permission model,
  Deepgram pricing, retention (`mip_opt_out`), Finalize/endpointing, rate limits, and the absence
  of a hard spending cap.
- Terminal and background-process control: local LiveKit server, worker, Next.js dev server,
  mock STT server, headless-Chrome checks.

## Concrete examples of what changed or was caught

Attribution is kept honest: "Kiro found" vs "the author caught in review; Kiro fixed".

1. **Kiro found:** LiveKit's per-track subscribe permission is caller-controlled, and a
   server-side unsubscribe isn't persistent. The architecture was changed to a two-room,
   token-grant split. Tests A, B, F1–F3.
2. **Kiro found:** the Deepgram plugin needs LiveKit's agent-job HTTP context, so it could not
   start in this worker. It was replaced with a direct WebSocket client.
3. **Kiro found (in E2E logs):** a caller already in the room at worker start got two readers,
   meaning double usage and duplicated audio. Fixed; test H.
4. **Kiro found:** the five-minute test timer started at worker boot, and callers rang forever
   with no worker. Fixed with a timer that starts with the first stream, plus an operator
   heartbeat and "Operator unavailable".
5. **Kiro corrected its own claims:** "ringing" was text-only; an earlier "audible audio" test
   ran with autoplay restrictions off and measured before the `<audio>` element. A real ringtone,
   test tone, and stage-by-stage playback checks were added.
6. **Kiro found (with property-based tests):** three detector bugs that every example-based
   test had missed, one of them a silent leak (`000-0000` never flagged). It also found an open
   leak case at the 2.5 s holdback. See "Property-based testing" above.
7. **Kiro found (seeded measurement):** a silent escape when the detector trimmed context
   before detecting on long final results. Also, the old leak accounting over-reported leaks
   for audio already masked. Both fixed.
8. **Kiro found:** the local mock STT recognizes nothing, so a listening test against it would
   relay unredacted voice with no warning. The heartbeat now flags it and callers see the red
   relay banner. It also found that a tone-test env var leaking between shells had contaminated
   an isolation run, which looked like a product failure. Flags hardened; clean rerun 10/10.
9. **Hook found:** concurrent hook firings collided on a fixed mock port. Fixed with port 0.
9a. **Author found by ear (live test 3); Kiro diagnosed and fixed:** every number was
   masked, including ages and pet counts. From the content-free worker events, Kiro traced it to
   end-of-speech releasing a number while it was still unresolved, and reproduced it offline.
   Kiro also noticed that no phone number was recognized as complete (no `mask:phone`), so only
   the experimental prefix rule had covered them. That remains open. The fix (author chose
   option a) is verified offline only.
9b. **Author found by ear (live test 4); Kiro reproduced and fixed:** an email's local part was
   heard before masking began. Kiro reproduced it offline (the new regression test R21 fails
   on the old code) and traced it to the end-of-speech shortcut. The author chose to remove
   the shortcut. While reproducing it, Kiro found a second, silent bug: the email span covered
   only the one word before "at", so "cedar dot" was never flagged. Kiro also found that some
   `leak:` events are 1-sample rounding edges, not audible escapes. The limitation that no
   fixed buffer protects across long pauses was the author's requirement to document; Kiro
   measured it (R23, probe evidence).
9c. **Author found by ear (live test 5); Kiro diagnosed:** an email after a 4 s pause was heard
   in full, and the worker logged nothing. Kiro identified this as a silent detector miss, not
   the documented after-holdback limitation. It showed offline that the old detector handled
   spoken forms across the pause but missed joined forms ("example.com"), and proposed that
   as the likely cause. **Live test 6 didn't support that:** every email came through as
   separate words, so test 5's miss remains unexplained. The author specified the fix's
   scope, the separation of recognition and audio-protection tests, the false-positive checks,
   and the documentation rule that missing `leak:` events prove nothing.
10. **Author caught in review; Kiro fixed:** missing STT silently defaulted to unredacted relay
   (now fail-closed); end-of-speech released audio up to the cursor (now bounded to the
   provider-confirmed interval, test R14); an instruction to set a Deepgram spend cap was wrong
   (no hard cap exists; documented). The author also directed the open-prefix experiment,
   the separation of masking from leak-reporting properties, the check of how the spec was
   actually produced, and the requirement to observe the hook firing before calling it verified.
11. **Kiro's own mistake:** a shell-quoting error echoed the local LiveKit dev secret into the
   session transcript (2026-11-07). It was never in a committed file. The secret was rotated
   in all four gitignored local files, and the tests re-passed on the new one.

## Candidates that could be added truthfully (only count once they exist and run)

| Feature | What it would be | Effort |
|---|---|---|
| MCP | Small MCP server exposing local test tooling (run suites, read content-free worker stats). | ~1 day |

## Version control

- Git initialized 2026-11-07. No history existed before that, so the first commit is labelled
  as a snapshot, not a reconstruction. Kiro features added afterwards are separate commits.
- A pre-commit scan checked every committed file for the actual LiveKit/Deepgram secret values,
  plus token patterns: 0 hits. Env files, the usage counter, the server binary, and local
  configs are gitignored.
- `DeadLine-Kiro-Start.md` (the build brief) is committed unchanged, with a provenance
  disclosure in `README.md`. Its contents were authored in ChatGPT/Codex (header: "Prepared
  October 30, 2026"). The file timestamps show only arrival: a copy was on the machine by
  17:06:04 UTC (Windows Recent entry), and it was placed in the workspace at 17:11:58 UTC,
  19 s after the session was created. They do not show when the text was written. Kiro never
  edited it. The earlier Oct 27 concept document is not included.

## Open items before submission

- Repository visibility: the submission requires a public repo; it is still private.
- A save-hook firing on the author's own editor save (agent-edit firings are already logged).
- Author decision on the open-prefix false-positive cost (tasks A5).
- A real-voice listening test (relay-test mode, or a newly authorized Deepgram window).

## Change log

- 2026-11-07: ledger created from repo audit.
- 2026-11-07: git initialized; snapshot commit.
- 2026-11-07: added steering (3 files, observed loaded) and the `PostFileSave` worker-test hook
  with `tests/run_fast.py` (command verified; first editor-save trigger pending).
- 2026-11-07: spec drift fixed (`tasks.md` status, `design.md` §12); author-confirmed audio
  playback recorded (`CHECKPOINT-audio-playback.md`).
- 2026-11-07: added property-based tests (Hypothesis); found and fixed 3 detector bugs; added to
  the save hook's fast suite; pinned worker requirements.
- 2026-11-07: PBT regrouped into masking / leak-reporting / false-positive / integrity groups,
  runs 3–6 saved, open-prefix experiment plus seeded tradeoff measurement; 4th bug (silent
  context-trim escape) found and fixed.
- 2026-11-07: hook now logs each firing to `.kiro/hook-runs.log`; status changed to "Used"
  after 9 observed firings on agent edits; the port-collision flakiness it exposed was fixed.
- 2026-11-07: surface recorded as Kiro IDE on Windows (author-stated). Specs reworded as
  spec-driven development in a Vibe/Autopilot session, per session metadata. MCP deferred by
  the author.
- 2026-11-07: build brief committed with a README provenance disclosure.
- 2026-11-07: hook log confirmed tracked; logger switched to repo-relative paths and existing
  entries sanitized; 21 more firings logged (30 total). Brief provenance corrected:
  timestamps document arrival, not authorship.
- 2026-11-23: steering `worker-pipeline.md` gained a rule: end of speech never releases an
  unresolved number (from live test 3; tests R18–R20).
- 2026-11-23: steering `worker-pipeline.md` gained the opt-in digit-pattern diagnostic rule
  (group lengths, timing, order only). It's guarded by `tests/test_digit_shape.py` (with a
  Hypothesis property, D3), which was added to the hook's fast suite. Verified on the local
  mock (`docs/evidence/digit-shape-mock-run.txt`): no raw digits or words in the log.
- 2026-11-23: steering `worker-pipeline.md` replaced its end-of-speech rules with "end of
  speech never bypasses the holdback" and a "don't overstate the buffer" rule. The property
  harness now ends with real trailing silence instead of an end-of-speech flush (i1 still
  checks nothing gets stuck). New regression tests R21–R24 (email/name split across
  utterances, the after-holdback limitation, email local part).
- 2026-11-23: after live test 5's silent email miss, the detector accepts joined, mixed and "@"
  email forms. New recognition suite `tests/test_email_detection.py` (22 cases incl. 10
  harmless; 5 fail on the old detector). Audio-protection tests R25–R28 are kept separate.
  Opt-in email-format diagnostic (`worker/email_shape.py`, markers only) with a Hypothesis guard
  (M3); verified on the local mock (`docs/evidence/email-shape-mock-run.txt`). Both suites are
  in the hook's fast runner. Steering `worker-pipeline.md` gained three rules: no `leak:`
  event is not evidence of safety, the email diagnostic is marker-only, and recognition tests
  stay separate from audio-protection tests.
- 2026-11-24: second spec drafted, `.kiro/specs/return-call/`: requirements, design, and tasks
  with 16 acceptance tests and 5 end-to-end scenarios. Written by the agent in the same
  Vibe session from the author's request. **Draft only: not reviewed, nothing implemented, no
  tests run.** It lists an NFR-2 exception (metadata-only persistence) and six open
  questions for the author. Live test 6 recorded: the joined-email hypothesis for test 5
  wasn't supported.
- 2026-11-24: return-call spec revised with the author's decisions: minimal temporary storage
  (opaque IDs, choices, schedule, expiry; deleted when the opportunity ends, at times that
  don't reveal a choice); configurable timing (30 min to choose, return 24 h after hang-up,
  15-min arrival window that governs only the start); local-time display; ring once. Now 22
  acceptance tests and 6 scenarios. Open question 1 settled, 6 partly settled, 2–5 open.
  Still not implemented. Live test 6 closed as recorded, with individual outcomes left
  unconfirmed.
- 2026-11-24: return-call prototype **built from the spec** after the author settled the open
  questions. It uses pure rules with 13 unit tests (`client/tests/returnLogic.test.mts`, node:test)
  and a two-path E2E (`tools/e2e/return-call.mjs`, 13/13, separate browser sessions on the mock
  STT): both return and complete a second call; one returns alone and sees "Tonight's return
  window has closed." It includes the busy-line and refresh-during-ring checks. Regression:
  diag-check 16/16, isolation 10/10. The spec's `tasks.md` records per-acceptance-test status,
  including tests not run (corrupt store, timing measurement, flag-off 404). Bugs Kiro found
  while testing and fixed: a byte-order mark it had written into `tsconfig.json` (Next refused
  to parse it); an `Intl.DateTimeFormat` option combination that threw and blanked the page; a
  refreshed ending recomputed from the wrong clock; and the mock worker exiting after its own
  300 s test window. Evidence: `docs/evidence/return-call-prototype.txt`.
- 2026-11-24: next upgraded 16.4.3 → 16.4.6 (security patch, separate commit); type-check,
  production build, unit 13/13, return-call E2E 13/13, diag-check 16/16, isolation 10/10.
  Demo-off check (`tools/e2e/return-demo-off.mjs`, 11/11): all demo endpoints 404 (Kiro found
  and fixed `/api/demo/clock` returning 200), no control or banner, real-time ring works.
  Decoded return-call token grants equal the first-call and intended permissions; tokens not
  recorded. The production build also flagged a store path that traced the whole project,
  which Kiro fixed. Evidence: `docs/evidence/return-call-demo-off-and-grants.txt`.
- 2026-11-24: return-call checkpoint written (`.kiro/specs/return-call/CHECKPOINT-prototype.md`) and a return-call status table added to the judges' README (TR6.2). Both restate existing evidence only: unit 13/13, browser 13/13, demo-off 11/11, isolation 10/10, diag-check 16/16, all on the mock recognizer. The live return-call test (TR6.3) is pending, needs the author's explicit authorization, and has not run. No new Kiro feature; the Specs row is unchanged.
- 2026-11-30: return-call **spec changed** (author decisions): FR-R5b, a fresh check-in from both callers after the window opens before any ring; FR-R5c, an interrupted ring keeps its timeout and then the neutral ending, with the revealed mutual opt-in documented as a limit; FR-R7 copy is now "The return window has closed." and its claim is scoped to a partner who never checks in. Design §12 (crash-state message, phone-width UI) and §13 (stale presence) added; tasks TR7.1–TR7.3 and tests AT-R23, AT-R24, S7, S8 added (open, not built). TR2.3 closed (`two-browser.mjs` 6/6, test unchanged). Phone-width walkthrough 11/11 on the mock recognizer. Attribution: Kiro's walkthrough run exposed the stale-presence ring, but Kiro first read it as a fault in its own test setup. The author decided it was a product gap and set the two-case rule. Evidence: `docs/evidence/phone-walkthrough.txt`.
