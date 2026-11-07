# Kiro usage ledger (evidence-only)

Purpose: a factual record of which Kiro features this project actually used, with the files
that prove it. Something goes in "Used" only if the repo contains evidence. Updated whenever
a feature is added. Last audited: 2026-11-07.

## Status by judging category

| Category | Status | Evidence |
|---|---|---|
| Surface (IDE / CLI / Web) | **Author to state** | Not determinable from the repo. Name the one surface you used; say plainly if you tried only one. |
| Crew | Not used | — |
| Custom agents | Not used | No `.kiro/agents/`. |
| Hooks | **Added** — command verified; first live trigger not yet observed | `.kiro/hooks/worker-fast-tests-on-save.json` (see below) |
| Specs | **Used** | `.kiro/specs/anonymous-call/` (see below) |
| Steering | **Used** | `.kiro/steering/` — 3 files, observed loaded into the agent's context (see below) |
| MCP | Not used | No workspace or user `mcp.json`. |
| Property-based testing | **Used** — found 3 real bugs | `tests/test_properties.py`, `docs/evidence/pbt-run-*.txt` (see below) |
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
  since the initial design and why. Was the guided Spec session workflow used, or were spec
  files written in chat? Author to state.

## Steering (used)

Added 2026-11-07. Each file records rules this project already followed during the build;
none are aspirational.

| File | Inclusion | Content |
|---|---|---|
| `.kiro/steering/safety-invariants.md` | always | Fail-closed audio, unredacted relay only behind an explicit flag, token-grant isolation, no secrets printed, no billable calls without authorization, never reset the usage counter, honest claims |
| `.kiro/steering/worker-pipeline.md` | fileMatch `worker/**/*.py` | Content-free diagnostics, detect before advancing, bounded end-of-speech, partial-identifier masking, one reader per track, shared limiter, which tests to run |
| `.kiro/steering/kiro-usage-ledger.md` | always | Keep this ledger current and tell the author when a Kiro feature is added |

Evidence it is consulted: right after the files were created, Kiro injected all three into
the agent's context as workspace rules during the same session. The ledger rule triggered the
update to this file.

## Hooks (added)

- `.kiro/hooks/worker-fast-tests-on-save.json` — trigger `PostFileSave`, matcher
  `worker[\\/].*\.py$`, command `worker\.venv\Scripts\python.exe tests\run_fast.py`.
- `tests/run_fast.py` runs the simulated redaction fixtures and the mock-Deepgram adapter tests.
  It strips Deepgram credentials from its environment, so the hook can't make an external or
  billable call.
- Verified: the command runs and exits 0 (redaction 18/18, mock 5/5, ~2 s). The matcher
  selects worker `.py` files and skips client, tests, and env templates.
- Not yet verified: the hook firing from a real editor save. Kiro activates new hooks at the
  next session start. Change the status to "Used" after the first observed run.

## Property-based testing (used)

Added 2026-11-07. `tests/test_properties.py` uses Hypothesis 6.170.15 (pinned in
`worker/requirements-dev.txt`): 8 properties, 300 generated examples each, about 8 s. It is
part of `tests/run_fast.py`, so the save hook runs it.

- **Generated inputs:** phone numbers as digit words, numerals, groups, or hyphen/dot-joined
  tokens; emails with word, word+digits, or spelled local parts; self-introductions; harmless
  phrases (age, height, pet count, times); random filler, word timing, pauses, splits into
  final results, result delays, frame sizes, holdbacks.
- **Properties:** phone/email/intro recall; no false positives on harmless phrases; pipeline
  accountability (a released identifier sample is masked or the leak is recorded, never
  silent); no leak with a holdback longer than the utterance; harmless audio untouched;
  contiguous release with nothing stuck after the final flush.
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
- **Open finding:** some generated cases still record a prefix leak even at the 2.5 s holdback
  (7/49 in run 2): slowly spoken long numbers whose first final has fewer than 3 digits. The
  leaks are recorded, not silent, so p5 passes. The fix trades false positives against delay
  and is the author's decision (tasks A5). An earlier run happened to show 0/31 at 2.5 s; that
  was sampling luck, not evidence.
- **Scope:** simulated STT. These properties test the detector and pipeline logic across a
  wide input distribution. They do not measure real recognition accuracy, and leak counts are
  a generated mix, not a real-world rate.
- **Attribution:** Kiro found all three bugs and the open finding by writing and running these
  tests. The author asked for property-based testing; the specific bugs weren't known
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
7. **Author caught in review; Kiro fixed:** missing STT silently defaulted to unredacted relay
   (now fail-closed); end-of-speech released audio up to the cursor (now bounded to the
   provider-confirmed interval, test R14); an instruction to set a Deepgram spend cap was wrong
   (no hard cap exists; documented).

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
- `DeadLine-Kiro-Start.md` (prior planning brief) is not committed yet, pending the author's
  decision; it contains business notes.

## Open items before submission

- Repository visibility: the submission requires a public repo; it starts private.
- First observed trigger of the save hook.
- Author to state: Kiro surface used; whether specs used the guided Spec workflow.

## Change log

- 2026-11-07: ledger created from repo audit.
- 2026-11-07: git initialized; snapshot commit.
- 2026-11-07: added steering (3 files, observed loaded) and the `PostFileSave` worker-test hook
  with `tests/run_fast.py` (command verified; first editor-save trigger pending).
- 2026-11-07: spec drift fixed (`tasks.md` status, `design.md` §12); author-confirmed audio
  playback recorded (`CHECKPOINT-audio-playback.md`).
- 2026-11-07: added property-based tests (Hypothesis); found and fixed 3 detector bugs; added to
  the save hook's fast suite; pinned worker requirements.
