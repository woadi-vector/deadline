# Return Call — Tasks and Acceptance Tests (prototype; under review)

> Implements `requirements.md` and `design.md` (revised 2026-11-24). **Prototype built
> 2026-11-24**: status per task below, and per acceptance test in "Verification status". The
> open questions were settled by the author (requirements §8). All audio tests use the local mock STT. No
> billable calls without explicit authorization.

## Acceptance tests

Levels: **U** unit (injected clocks and config), **A** API in-process, **E** two-browser E2E
(fake mic, mock STT, demo clock), **I** live LiveKit isolation.

| ID | Covers | Level | Test | Pass condition |
|---|---|---|---|---|
| AT-R1 | FR-R3, AC-R1 | U, A | For a Yes caller, build the `choose` reply and every pre-ring `status` reply under four partner states: Yes, No, not chosen, Yes but absent. Same clocks. | All four are byte-identical |
| AT-R2 | privacy rule | U | Call the pre-ring and `closed` view builders with a partner half whose fields throw on read | No exception |
| AT-R3 | FR-R5, AC-R2 | U | Matrix: both choices × both presences × before, inside, or after the window × operator up or down | A ring is created only for both Yes ∧ both present ∧ inside the window ∧ operator up |
| AT-R4 | FR-R5 ring once | U, E | Mutual pair rings; both send heartbeats repeatedly; A refreshes during the ring (under the presence timeout) | Exactly one ring record; the same ring continues; no second ring |
| AT-R5 | FR-R6, AC-R4 | U, E | Both arrive at minute 14:30 of 15. Ring at 14:30; answer at 15:10; talk 10 min. | Ring allowed; answer accepted past the window; call continues; record deleted at hang-up |
| AT-R6 | FR-R6 | U | Both arrive at minute 15:01 | No ring; the window is over |
| AT-R7 | FR-R7, AC-R3 (**one caller declines**) | U, E | A Yes, B No; A waits | A: `instructions`, then `waiting` until exactly `windowEnd`, then `closed`; the client shows the neutral outcome. Never earlier, never ringing. |
| AT-R8 | FR-R7, AC-R3 (**one caller fails to return**) | U, E | A and B Yes; B absent all window | A's view sequence, timing, and bytes equal AT-R7 at every step |
| AT-R9 | FR-R8 | A | B chose No; calls `status` and `answer` in every phase | `status` is always `closed`; `answer` gets 403; nothing about A is returned |
| AT-R10 | NFR-R2 | A | Compare `closed` replies for a No key, an unknown key, and a deleted record's key | Byte-identical (same clocks) |
| AT-R11 | NFR-R2, AC-R8 | U | Deletion times across: neither Yes; one Yes; both Yes, no call; call held | Deleted at `choiceDeadline` / `windowEnd` / `windowEnd` / hang-up. With any Yes, the deletion time doesn't depend on the partner's choice. |
| AT-R12 | FR-R10, AC-R6 (**refresh while waiting**) | U, E | Mutual Yes. A refreshes while waiting: under the presence timeout, then over it. Then B arrives. | Own state restored each time; presence kept under the timeout; absent then present over it; a single ring once both are present |
| AT-R13 | FR-R10 | E | Refresh while choosing, after choosing, ringing, in call, and after the window | Each restores that caller's own state; after the window, the neutral outcome from local memory |
| AT-R14 | FR-R4, AC-R5 | E | Browser A in America/Chicago, browser B in Europe/Berlin | Both show the exact date, time, and zone; both are the same instant |
| AT-R15 | NFR-R4, AC-R10 | U | Set every timing variable to non-defaults; create a pair; change the settings again | The new pair uses the first values; an existing pair keeps its stored instants |
| AT-R16 | FR-R11, AC-R7 (**demo clock**) | A, E | Flag unset vs set; S1–S3 with Advance | Unset: no control, 404. Set: exact label, banner, reset. Advance opens the window now; S1 rings once; S2 and S3 end neutral; choice deadline unaffected. |
| AT-R17 | FR-R9 | A, E | Mutual Yes, both present, worker stopped, then restarted inside the window | No tokens; `operator_unavailable`; rings after the restart |
| AT-R18 | FR-R1 | A, E | Only one caller connected; a client posting `seen` with no partner present; a third pick-up | No offer without server-observed co-presence; third caller gets `409 line_busy` |
| AT-R19 | NFR-R1, NFR-R3 | U | Inspect the store file and server logs after each scenario | Only the design §3 fields; caller IDs are hashes; no keys, nicknames, IPs, user agents, audio, or transcripts |
| AT-R20 | NFR-R5, AC-R9 | I | Isolation suite with return-call tokens; grant inspection | Grants identical to milestone 1; isolation 10/10 |
| AT-R21 | design §10 | A | Corrupt the store file | Return APIs answer 503; nothing rings; first call still works |
| AT-R22 | FR-R3 (timing) | U, A | Code check: no partner-dependent awaits. Time 200 replies per partner state. | No such awaits; medians within noise. Reported as a measurement, not a guarantee. |
| AT-R23 | FR-R5b (**partner leaves before the ring**) | U, E | A and B Yes; B closes the tab 5 s before the window opens; A waits | No ring. A's view sequence, timing, controls, and replies equal AT-R7 at every step |
| AT-R24 | FR-R5c (**partner leaves after the ring starts**) | U, E | Mutual Yes, both check in, ring starts; B closes the tab 5 s into the ring | The ring lasts its original timeout; then A gets `closed` and "The return window has closed."; no second ring; nothing else about B is shown |

## End-to-end scenarios (two browsers, demo clock, mock STT)

| ID | Script | Expected |
|---|---|---|
| S1 mutual yes | Call → both Yes → Advance → both return | One ring; both answer; the return call connects through the worker; banner visible |
| S2 one declines | Call → A Yes, B No → Advance → A waits | A waits to the window end, then the neutral outcome; B: closing message; no ring |
| S3 one fails to return | Call → both Yes → Advance → only A returns | Identical to S2 for A |
| S4 refresh while waiting | S1 with A refreshing under and over the presence timeout | One ring once both are present |
| S5 minute-14 start | S1, but both arrive with 30 s left in the window | Ring, answer past the window end, call continues |
| S6 demo off | S1 with the flag unset | No control or banner; window at the real return time only |
| S7 stale check-in | S3, but B closes the tab 5 s before Advance | Identical to S2 for A (FR-R5b) |
| S8 interrupted ring | S1, but B closes the tab during the ring | Ring runs to its timeout; then the neutral outcome (FR-R5c) |

## Tasks

### Phase R0 — Review (gate)
- [x] **TR0.1** Author settles requirements §8 questions 2–5 and the wording in 6. Confirms the FR-R5 interpretation (a new ring only after one ends unanswered, within the window).

### Phase R1 — Store, clock, config, lifecycle (no UI)
- [x] **TR1.1** `clock.ts`, `returnConfig.ts` (AT-R15).
- [x] **TR1.2** `returnStore.ts`: record (design §3 fields only), atomic file, deletion sweep, fail closed on corrupt (AT-R11, AT-R19, AT-R21).
- [x] **TR1.3** Lifecycle and views; privacy-isolated builders; ring once; start-only window (AT-R1–R6, AT-R10).
- [ ] **TR1.4** Client unit-test runner: `cd client; node --test tests/returnLogic.test.mts` (Node built-in type stripping; 13 tests). Not yet in a fast suite or the save hook (which watches `worker/` only).

### Phase R2 — First-call integration
- [x] **TR2.1** Token route: call registry, `lineKey`, `409 line_busy` (AT-R18).
- [x] **TR2.2** `/api/call/seen`, `/api/call/ended` (AT-R18).
- [x] **TR2.3** Re-run milestone-1 E2E: `diag-check.mjs` 16/16 and `two-browser.mjs` **6/6** (2026-11-30, production build, mock STT, test unchanged). The earlier 5/6 miss (a pick-up right after a worker crash got "line busy") was fixed by choosing the message from worker health; see design §12. Evidence: `docs/evidence/phone-walkthrough.txt`.

### Phase R3 — Return API
- [x] **TR3.1** `offer`, `choose`, `status`, `answer`, `hangup` (AT-R7–R9, AT-R17, AT-R22).
- [x] **TR3.2** Return-call token path reuses `callerTokens()`; isolation 10/10; issued return-token grants decoded and compared (AT-R20).

### Phase R4 — UI
- [x] **TR4.1** "Talk again?"; instructions with local-time display; waiting; ringing; neutral outcome; closing message. Phone-style copy; keyboard and tap accessible (AT-R14).
- [x] **TR4.2** Client memory and refresh restore (AT-R12, AT-R13).

### Phase R5 — Demo clock
- [x] **TR5.1** `/api/demo/advance`, `/reset`, flag-gated; line vs real time per design §9.
- [x] **TR5.2** Labeled control and persistent banner (AT-R16).

### Phase R6 — End-to-end and evidence
- [x] **TR6.1** `tools/e2e/return-call.mjs`: S1–S6 on the mock STT; results to `docs/evidence/`.
- [x] **TR6.2** `docs/KIRO-USAGE.md` and evidence updated; README section for judges (return-call status) and `CHECKPOINT-prototype.md` written 2026-11-24.
- [ ] **TR6.3** (Optional, explicit authorization only) one live mutual-yes return call on real STT.
- [x] **TR6.4** Phone-width walkthrough (`tools/e2e/phone-walkthrough.mjs`, 390x844, two sessions, mock STT): 11/11 on the production build after the UI pass. Decline vs no-show identical when the partner never checks in. Evidence: `docs/evidence/phone-walkthrough.txt`, `docs/evidence/phone-walkthrough/`.

### Phase R7 — Stale presence (author decision 2026-11-30; not built)
- [ ] **TR7.1** Fresh check-in after the window opens before any ring (FR-R5b, design §13). Unit tests for AT-R23.
- [ ] **TR7.2** Interrupted ring keeps its original timeout, then the neutral outcome (FR-R5c). Unit tests for AT-R24.
- [ ] **TR7.3** Walkthrough cases S7 and S8 on the mock STT; then re-scope the decline-equals-no-show wording in the README, design pack, and Devpost entry.

## Verification status (2026-11-24, local prototype)

Evidence: `docs/evidence/return-call-prototype.txt`. **U** = unit test passed, **E** = two-browser
E2E check passed (separate sessions, fake mic, mock STT), **—** = not run. Re-run on next 16.4.6: unit 13/13, return-call E2E 13/13, diag-check 16/16, isolation 10/10.

| ID | Status | How |
|---|---|---|
| AT-R1 identical Yes replies | Verified | U (byte-identical timelines across 4 partner states); E (P2: reply identical before and after the partner declines) |
| AT-R2 privacy rule | Verified | U (partner-field trap) |
| AT-R3 start condition matrix | Verified | U |
| AT-R4 one attempt; refresh resumes | Verified | U; E (refresh during ring: same `ringEndsAt`) |
| AT-R5 minute-14 start | Verified (unit) | U only. Not exercised in the browser. |
| AT-R6 after the window | Verified (unit) | U |
| AT-R7 decline | Verified | U; E (P2: waiting, then the neutral outcome at the window end; wording now "The return window has closed.") |
| AT-R8 no-show equals decline | Verified | U (identical timelines); E (phone walkthrough B vs C, 2026-11-30: same copy, timing within 2 ms, controls, replies, no ring) for a partner who never checks in during the window. Not covered: a partner who leaves just before or during the window (AT-R23, AT-R24). |
| AT-R9 No caller | Verified | U; E (decliner sees "Thanks. This line is closed.") |
| AT-R10 closed equality (No/unknown/deleted) | By construction | One code path returns the same constant; not separately tested |
| AT-R11 deletion timing | Verified | U; store empty after both E2E paths |
| AT-R12 refresh while waiting | Partly | E2E refreshes during the ring and after the window; a refresh while waiting not run |
| AT-R13 refresh in each phase | Partly | Ring and after-window verified; refresh during a first call counts as hang-up (design §12) |
| AT-R14 local time zones | Verified | E (America/Chicago shows CST; Europe/Berlin shows GMT+1; same instant) |
| AT-R15 configurable timing | Verified | U; E used RETURN_WINDOW_MINUTES=1 |
| AT-R16 demo clock | Verified | E with the flag on (label, banner, advance, same rules). Flag off: `/api/demo/clock`, `/advance`, `/reset` all 404; control and banner absent; a real-time return ring and call still work (`return-demo-off.mjs`). |
| AT-R17 operator absent | Verified (unit) | U (operator down: no start, attempt kept) |
| AT-R18 line busy | Verified | E (a waiting caller blocks the ring without using the attempt; the line rings when it frees; a pick-up during the return call gets "line busy") |
| AT-R19 store contents | Partly | Store after both paths: no records, no nicknames, keys, or IPs. Field list enforced by the record type; not inspected on a live record. |
| AT-R20 isolation | Verified | Isolation 10/10. Decoded grants of issued tokens: return-call ingest and playout equal the first-call grants and the intended permissions (ingest `canPublish=true, canSubscribe=false, canPublishData=false`; playout `canPublish=false, canSubscribe=true, canPublishData=false`), with the same rooms and 3600 s TTL. Tokens not recorded. |
| AT-R21 corrupt store | — | Not run |
| AT-R22 timing measurement | — | Not run |