# Return-Call Prototype Checkpoint
Status: **Prototype built and verified locally on the MOCK recognizer. The live return-call test (TR6.3) is pending and has not run. No billable calls were made for this milestone.**
Date: 2026-11-24. Stack at the time: Next 16.4.6, LiveKit server 1.13.11.

## What exists
- Rules, config and store (`clock.ts`, `returnConfig.ts`, `returnStore.ts`) with pure lifecycle logic and views that never read partner data before a ring.
- Token route with a call registry, `lineKey` and `409 line_busy`; `/api/call/seen`, `/api/call/ended`.
- Return API: `offer`, `choose`, `status`, `answer`, `hangup`. Return-call tokens come from the same `callerTokens()` as a first call.
- UI: "Talk again?", local-time instructions, waiting, ringing, a neutral outcome, closing message.
- Demo clock: `/api/demo/advance`, `/reset`, gated by `DEMO_CONTROLS`. With the flag off the endpoints return 404.

## Results (all local, mock recognizer, fake microphones, separate browser sessions)
| Check | Result |
|---|---|
| `node --test tests/returnLogic.test.mts` (in `client/`) | 13/13 |
| `tools/e2e/return-call.mjs` (S1–S6 paths) | 13/13 |
| `tools/e2e/return-demo-off.mjs` | 11/11 |
| `tests/test_isolation.py` (live local LiveKit) | 10/10 |
| `tools/e2e/diag-check.mjs` after the token-route change | 16/16 |
Evidence: `docs/evidence/return-call-prototype.txt`, `docs/evidence/return-call-demo-off-and-grants.txt`.

## Safety invariants checked
- **Grants unchanged.** Decoded grants of issued tokens: ingest `canPublish=true, canSubscribe=false, canPublishData=false`; playout `canPublish=false, canSubscribe=true, canPublishData=false`. Same rooms and 3600 s TTL for first and return calls. Tokens were decoded in memory and not recorded.
- **Decline and no-show look the same** to the waiting caller (identical timelines in the unit test; the decline path in the browser).
- **Storage is minimal.** The record holds opaque IDs, choices, the schedule and an expiry. After both browser paths the store was empty. A field list is enforced by the record type; a live record was not inspected.
- **Audio fail-closed behavior is the first call's**, unchanged. The return call adds no new audio path.

## Found and fixed during this milestone
- `/api/demo/clock` returned 200 with demo mode off. Kiro found it with the demo-off check and fixed it; it now returns 404.

## Not verified
- **No real recognition.** The mock recognizes nothing, so these runs relayed unredacted audio under the red banner. The return call has never run on Deepgram.
- Browser checks show signals and page states, not audibility.
- Unit-only: AT-R5 (ring starts in minute 14, answered after the window) and AT-R8 (no-show equals decline). AT-R10 holds by construction (one code path), not by a separate test.
- Partly: AT-R12/AT-R13 (refresh while waiting not run), AT-R19 (no live record inspected).
- Not run: AT-R21 (corrupt store), AT-R22 (timing measurement), and `two-browser.mjs` after the change.
- TR1.4: the client unit tests are not in `tests/run_fast.py` or the save hook (which watches `worker/` only).
- One pair, one shared line; resume needs the same browser profile; no test with two people on two devices.

## Pending, requires explicit authorization
- **TR6.3** One live mutual-yes return call on real recognition. Billable (Deepgram). Do not run without the author authorizing that specific test. Before it: check current Deepgram pricing, confirm `mip_opt_out=true`, and use the worker's usage cap and five-minute window (`tools\live\start-live-window.ps1`). Deepgram has no enforceable hard spend cap.
- Whatever the result, record it as one tester, one machine, scripted fictional details.

## Addendum, 2026-11-30: phone-width pass, TR2.3, stale presence
All local, mock recognizer, production build. No billable calls.
- **TR2.3 closed.** `two-browser.mjs` 6/6 with the test unchanged. The earlier miss (a pick-up right after a worker crash got "line busy") is fixed: the message now follows worker health, and slot cleanup is unchanged (design §12).
- **Regression:** unit 13/13, `diag-check.mjs` 16/16, `return-call.mjs` 13/13 (a pick-up during a healthy return call still gets "line busy").
- **Phone-width walkthrough** (`tools/e2e/phone-walkthrough.mjs`, 390x844, two sessions): 11/11. Decline vs no-show identical in copy, timing (2 ms apart), buttons, status replies, and no ring, notification or vibration, **when the partner never checks in during the window**.
- **Stale presence found, specified, not built.** A partner who chose Yes and closed the tab less than 15 s before the window opened still counted as present, so the waiting caller's line rang alone, which reveals the Yes. Author decision: FR-R5b (fresh check-in from both after the window opens) and FR-R5c (an interrupted ring keeps its timeout, then the neutral ending; the mutual opt-in it reveals is a documented limit). Tasks TR7.1–TR7.3; tests AT-R23, AT-R24, S7, S8.
- **UI pass:** Audio check collapsed; 44 px tap targets for the choice rows and call controls; readable demo-clock reset; "The return window has closed."; tagline "Talk before you trade profiles." Record from a production build.
- **Not re-run:** `audio-check.mjs` (needs the worker in tone-test mode; it now opens the collapsed panel first), `return-demo-off.mjs`, isolation.
- **Still pending:** TR6.3, the live return call on real recognition, which needs the author's explicit authorization.