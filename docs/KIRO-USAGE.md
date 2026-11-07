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
| Property-based testing | Not used | All tests are example/fixture based (`tests/`). |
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
- **Known gap (fix before submission):** all 24 `tasks.md` checkboxes are still unchecked, and
  `design.md` predates later changes (direct Deepgram WebSocket client, operator heartbeat,
  tone-test mode). The checkpoints hold the real progress. Was the guided Spec session workflow
  used, or were spec files written in chat? Author to state.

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
6. **Author caught in review; Kiro fixed:** missing STT silently defaulted to unredacted relay
   (now fail-closed); end-of-speech released audio up to the cursor (now bounded to the
   provider-confirmed interval, test R14); an instruction to set a Deepgram spend cap was wrong
   (no hard cap exists; documented).

## Candidates that could be added truthfully (only count once they exist and run)

| Feature | What it would be | Effort |
|---|---|---|
| PBT | Hypothesis-based tests that generate identifiers (digit/word mixes, hyphenation, chunk splits, pauses) and harmless numbers, asserting masking and no-false-positive properties against the pipeline. | Low–medium |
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

- Spec drift: `tasks.md` checkboxes and `design.md` (see Specs above).
- Repository visibility: the submission requires a public repo; it starts private.

## Change log

- 2026-11-07: ledger created from repo audit.
- 2026-11-07: git initialized; snapshot commit.
- 2026-11-07: added steering (3 files, observed loaded) and the `PostFileSave` worker-test hook
  with `tests/run_fast.py` (command verified; first editor-save trigger pending).
