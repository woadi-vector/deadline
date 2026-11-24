# Return Call — Tasks and Acceptance Tests (draft for review)

> Implements `requirements.md` and `design.md`. Status: `[ ]` for all. Nothing is implemented,
> and implementation waits for the author's review of the requirements (as in milestone 1).
> Every test that uses audio runs against the local mock STT. No billable calls without
> explicit authorization.

## Acceptance tests

Levels: **U** unit (injected clocks), **A** API route in-process, **E** two-browser E2E (fake
mic, mock STT, demo clock), **I** live LiveKit isolation.

| ID | Covers | Level | Test | Pass condition |
|---|---|---|---|---|
| AT-R1 | FR-R3, AC-R1 | U, A | For a Yes caller, build the `choose` reply and every pre-ring `status` reply under four partner states: Yes, No, not yet chosen, chosen but absent. Same injected clocks. | All four replies are byte-identical |
| AT-R2 | FR-R3 (privacy rule) | U | Call the pre-ring view builder with a partner half whose fields throw on any read | No exception: the builder never reads the partner |
| AT-R3 | FR-R6, AC-R2 | U | Matrix: own and partner choice × own and partner presence × before, inside, or after the window × operator up or down | `ringing` only when both chose Yes, both are present, inside the window, operator up. Never otherwise. |
| AT-R4 | FR-R7, AC-R3 (**one caller declines**) | U, E | A chooses Yes, B chooses No. A waits through the window. | A sees `waiting` until exactly `windowEnd`, then `ended_neutral`. Never earlier, never ringing. B always sees `closed`. |
| AT-R5 | FR-R7, AC-R4 (**one caller fails to return**) | U, E | A and B choose Yes; B never opens the page in the window | A's view sequence and reply bytes equal AT-R4's at every step |
| AT-R6 | FR-R9, AC-R5 (**refresh while waiting**) | U, E | Mutual Yes. A refreshes while waiting: once under 15 s, once over 15 s. Then B arrives. | Under 15 s: A's view restored and presence kept. Over 15 s: A is absent until reloaded, then present. The pair rings once both are present. |
| AT-R7 | FR-R9 | E | Refresh while ringing (under 15 s), and while in the return call | Ring continues; call reconnects through fresh tokens with the same grants |
| AT-R8 | FR-R4 | A | B chose No, then calls `status` and `answer` at every phase | `status` always returns `closed`; `answer` is refused (403); nothing about A is returned |
| AT-R9 | FR-R2, FR-R11 | U | A chooses Yes and presses Advance; B hasn't chosen yet | B's choice deadline is unchanged (real time). If B then chooses Yes in time and both are present, they ring. If B misses the deadline, B counts as No and A gets AT-R4's outcome. |
| AT-R10 | FR-R11, AC-R6 (**demo control**) | A, E | With `DEMO_CONTROLS` unset: is the control rendered, and do `/api/demo/*` respond? With it set: press Advance in each scenario. | Unset: not rendered, 404. Set: exact label shown; banner while offset > 0; reset works; the window opens now; rings only for mutual Yes plus mutual presence (S1). S2 and S3 still end neutral. |
| AT-R11 | FR-R10 | A, E | Mutual Yes, both present, worker stopped | No tokens issued; both see `operator_unavailable`; rings when the worker returns inside the window |
| AT-R12 | FR-R1 | A, E | A call where only one caller ever connected; a client posting `/api/call/seen` with no partner in the room; a third pick-up during a call | No offer without server-observed co-presence; third caller gets `409 line_busy` and is never paired |
| AT-R13 | NFR-R4, AC-R7 | I | Run `tests/test_isolation.py` with return-call tokens, plus grant inspection of `/api/return/answer` output | Grants identical to milestone 1; isolation 10/10 |
| AT-R14 | NFR-R1–R3, AC-R8 | U | Inspect the store file after each scenario; inspect server logs | Only the fields in design §3; key hashes, never keys; no IP or user agent; purge at `min(windowEnd, callEndedAt) + 10 min`, the same whatever the choices |
| AT-R15 | design §10 | A | Corrupt the store file | Return APIs answer 503; nothing rings; first-call path still works |
| AT-R16 | FR-R3 (timing) | U, A | Code check plus measurement: `choose` and pre-ring `status` don't await anything that depends on the partner. Time 200 replies per partner state. | No partner-dependent awaits; median times within noise across the four states. Reported as a measurement, not a guarantee. |

## End-to-end scenarios (two browsers, demo clock, mock STT)

| ID | Script | Expected |
|---|---|---|
| S1 mutual yes | Call → both Yes → A presses Advance → both on the return page | Both ring; both answer; return call connects through the worker; banner visible throughout |
| S2 one declines | Call → A Yes, B No → Advance → A waits | A: `waiting` until window end, then the neutral message. B: `closed`. No ring. |
| S3 one fails to return | Call → both Yes → Advance → only A on the page | Same as S2 for A, at the same time and with the same text |
| S4 refresh while waiting | S1 with A refreshing twice while waiting (under 15 s and over 15 s) | Rings once both are present |
| S5 demo off | S1 with the flag unset | No control or banner; window opens at the real scheduled time only |

## Tasks

### Phase R0 — Review (gate)
- [ ] **TR0.1** Author reviews `requirements.md`. Decides the NFR-2 exception (NFR-R1), the defaults in §7, and open questions 1–6.

### Phase R1 — Store, clock, state machine (no UI)
- [ ] **TR1.1** `client/lib/clock.ts`: `realNow`/`lineNow`, injectable for tests.
- [ ] **TR1.2** `client/lib/returnStore.ts`: pair model (design §3 fields only), atomic JSON file, purge sweep, fail closed on corrupt (AT-R14, AT-R15).
- [ ] **TR1.3** State machine and views, with the pre-ring view builder isolated from the partner's half (AT-R1, AT-R2, AT-R3, AT-R9).
- [ ] **TR1.4** Unit test runner for the client (e.g. `node --test` with tsx); add to a fast suite and the save hook's matcher if appropriate.

### Phase R2 — First-call integration
- [ ] **TR2.1** Token route: call registry, `lineKey` issuance, `409 line_busy` (AT-R12).
- [ ] **TR2.2** `/api/call/seen`: server-observed co-presence through RoomService, rate-limited (AT-R12).
- [ ] **TR2.3** Re-run milestone-1 E2E (`two-browser.mjs`, `diag-check.mjs`) to confirm nothing regressed.

### Phase R3 — Return API
- [ ] **TR3.1** `/api/return/offer`, `/choose`, `/status` (heartbeat), `/answer` (AT-R1, AT-R4–R8, AT-R11, AT-R16).
- [ ] **TR3.2** Return-call token path reuses `callerTokens()`; isolation re-test (AT-R13).

### Phase R4 — UI
- [ ] **TR4.1** "Talk again?" Yes/No after hang-up; instructions; waiting; ringing; neutral end; closed. Phone-style copy; keyboard and tap accessible.
- [ ] **TR4.2** Refresh restore from `localStorage` (AT-R6, AT-R7).

### Phase R5 — Demo control
- [ ] **TR5.1** `/api/demo/advance` and `/reset`, flag-gated (404 when off). Line time vs real time exactly as design §9.
- [ ] **TR5.2** Labeled control and persistent banner (AT-R10).

### Phase R6 — End-to-end and evidence
- [ ] **TR6.1** `tools/e2e/return-call.mjs`: scenarios S1–S5 on the mock STT; save results to `docs/evidence/`.
- [ ] **TR6.2** Update `docs/KIRO-USAGE.md`, the README (judges: how to use the demo control), and a checkpoint.
- [ ] **TR6.3** (Optional, only with explicit authorization) one live mutual-yes return call on real STT.

## Notes
- The return call adds metadata-only persistence; audio, transcripts, and detector output are never stored (NFR-R1).
- No claim of anonymity. The flow avoids revealing a choice; voice and conversation content can still identify people (NFR-R5).
