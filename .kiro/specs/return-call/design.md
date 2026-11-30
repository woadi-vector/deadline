# Return Call — Design (prototype; under review)

> Implements `requirements.md` (FR-R#, NFR-R#, AC-R#). Revised 2026-11-24 for the author's
> decisions. **Built 2026-11-24 as a local prototype; see §12 for how the build differs from the
> sections above.** The audio path reuses milestone 1 unchanged: two-room token grants,
> the relay worker, fail-closed redaction, and the operator-presence check. Everything new is
> in the Next.js server (API routes plus one server-only store) and the client page.

## 1. Overview

```
first call (milestone 1)          choice (≤ 30 min)          arrival window (15 min, start only)
 token route ──► call registry ──► /api/return/choose ──► /api/return/status  (poll = heartbeat)
 (line busy,      (2 caller IDs,     (same reply for          ├─ instructions / waiting   (same for every Yes)
  line keys)       seen together)     every Yes)               ├─ ringing   (once: both Yes + both present)
                                                               ├─ in_call   (lasts until hang-up)
                                                               └─ closed    (No, unknown, or deleted record)
 client keeps its OWN return state in localStorage → shows the neutral outcome after the window
```

The server decides every server-side state. The client renders the server's view, plus its
own remembered choice and schedule. That memory lets it show the neutral outcome after the
record is deleted, without the server revealing anything.

## 2. Components

| Component | Where | Role |
|---|---|---|
| Call registry | `client/lib/returnStore.ts` (server only) | The open first call: two caller IDs, "seen together" flag, hang-up time |
| Pair store | same module; `client/.data/return-calls.json` (gitignored), atomic write | Pair records (§3), demo offset |
| Presence | in-memory map in the same module | `lastSeen` per caller ID; expires after the presence timeout; never persisted |
| Clock | `client/lib/clock.ts` | `realNow()`, `lineNow() = realNow() + demoOffset`. Every rule names its clock; tests inject both. |
| Config | `client/lib/returnConfig.ts` | `RETURN_CHOICE_MINUTES=30`, `RETURN_DELAY_MINUTES=1440`, `RETURN_WINDOW_MINUTES=15`, `RETURN_RING_SECONDS=45`, `RETURN_PRESENCE_SECONDS=15`. Read once per pair at creation, and copied into the record as instants (§3). |
| API routes | `client/app/api/return/*`, `client/app/api/demo/*` | §5 |
| Return UI | `client/app/page.tsx` plus a `ReturnPanel` component | Server views plus the caller's own local memory (§8) |

The worker doesn't change.

## 3. Stored record (complete; NFR-R1)

```ts
type Choice = "yes" | "no";            // null = not chosen
interface PairRecord {
  pairId: string;                      // random 128-bit, opaque
  callerIds: [string, string];         // sha256(lineKey); the key itself is never stored
  choices: [Choice | null, Choice | null];
  choiceDeadline: number;              // REAL ms: hang-up + choice period
  returnAt: number;                    // LINE ms: hang-up + return delay
  windowEnd: number;                   // LINE ms: returnAt + arrival window
  expiresAt: number;                   // LINE or REAL ms per §7; the deletion time
  // transient call state (only while ringing or connected):
  ringStartedAt: number | null;        // LINE ms
  answered: [boolean, boolean];
  inCall: boolean;
}
interface StoreFile { pairs: PairRecord[]; demoOffsetMs: number }
```

No nicknames, IPs, user agents, contact details, audio, transcripts, or detector output.
The caller's display name for the return call comes from that caller's own browser when they
answer, and isn't stored.

## 4. Pair lifecycle (server)

```
[first call, both seen] ──hang-up──► [choosing]  (until choiceDeadline, REAL time)
        │                                 │
        │      neither chose Yes at deadline ──► DELETE (§7)
        ▼                                 ▼
                                  [scheduled]  (lineNow < returnAt)
                                          │ lineNow ≥ returnAt
                                          ▼
       ┌──────────────────────────[window open]──── lineNow ≥ windowEnd, not ringing, not in call ──► DELETE
       │                                  │ both Yes ∧ both present ∧ operator ∧ lineNow < windowEnd
       │                                  ▼
       │  ring timeout / a caller leaves [ringing]  (one ring; answering allowed until timeout,
       └──────────── (if window open) ◄───┤          even past windowEnd)
                     else DELETE          │ both answered
                                          ▼
                                     [in_call] ── hang-up ──► DELETE
```

- A missing choice at `choiceDeadline` counts as No internally. Nothing is signalled to the partner.
- **Ring once:** the ring condition is evaluated on every heartbeat. A ring is created only
  if none is active (`ringStartedAt === null`), so refreshes and repeated heartbeats never
  start a second one. A ring ends when it's answered, times out, or loses a caller. A new
  ring is possible only if both are present again and `lineNow < windowEnd` (FR-R5,
  interpretation to confirm).
- **Window governs start (FR-R6):** only the transition into `ringing` checks `windowEnd`.
  Answering checks only the ring timeout. `in_call` ignores the window.

## 5. API

All `POST` JSON with `Authorization: Bearer <lineKey>` (except `/api/token`). Every reply
includes `lineNow` and `demo: {enabled, offsetMs}`.

| Route | When | Reply |
|---|---|---|
| `/api/token` (extended) | first pick-up | Existing fields plus `lineKey`. A third caller during an open call gets `409 line_busy`. |
| `/api/call/seen` | every 5 s during the first call | `{ok:true}`. The server checks LiveKit (RoomService) and marks the call "seen together" when both identities are in the playout room together. Rate-limited per call. |
| `/api/call/ended` | hang-up (also inferred server-side when both have left) | `{ok:true}`. Records the hang-up time once and creates the pair record. |
| `/api/return/offer` | after hang-up | `{view:"choose", choiceDeadline}` for a seen-together call, else `{view:"closed"}` |
| `/api/return/choose` | Yes or No | Yes: `{view:"instructions", returnAt, windowEnd}`. No: `{view:"closed"}`. Built only from the caller's own half and the schedule. |
| `/api/return/status` | every 5 s on return screens (heartbeat) | A view from §6 |
| `/api/return/answer` | Answer while `ringing`; reconnect while `in_call` | Milestone-1 `callerTokens(displayName)` output, only if the view is `ringing` or `in_call`, the operator is present, and the key matches |
| `/api/return/hangup` | return call ends | `{view:"closed"}`; deletes the record |
| `/api/demo/advance` | demo button | `404` unless `DEMO_CONTROLS=1`. With a valid key, sets `demoOffsetMs` so `lineNow = returnAt` of the caller's pair; never moves backward. |
| `/api/demo/reset` | demo button | `404` unless enabled; sets `demoOffsetMs = 0` |

## 6. Views and the privacy rule

| View | To | Condition | Reveals about the partner |
|---|---|---|---|
| `choose` | not chosen | `realNow < choiceDeadline` | nothing |
| `instructions` | Yes | `lineNow < returnAt` | nothing |
| `waiting` | Yes | window open, no active ring | nothing |
| `ringing` | Yes | active ring | mutual yes (by design) |
| `in_call` | Yes | both answered | mutual yes |
| `closed` | No caller, unknown key, or deleted record | always | nothing (identical bytes in all three cases) |

**Privacy rule.** The functions that build `choose`, `instructions`, `waiting` and `closed`
receive only the caller's own half of the record, the schedule, and the clocks. They can't
read the partner's choice or presence, and a unit test enforces that (AT-R2). The ring check is
the only code that reads both halves; it outputs only `ringing`. A busy line or an absent
operator leaves both callers on `waiting` (nothing revealed) and doesn't use up the attempt.
Every view is computed from one record read, without awaiting anything partner-dependent.

## 7. Deletion (NFR-R2)

| Situation | Deleted at | Why it's safe |
|---|---|---|
| Neither chose Yes | `choiceDeadline` (real) | No Yes caller exists to notice. A No caller gets `closed` before and after deletion, the same bytes. |
| Any caller chose Yes, no call started | `windowEnd` (line), or the end of an active ring that began before `windowEnd` | Same time whatever the partner chose |
| Return call happened | at `/api/return/hangup`, or when both leave the rooms | The opportunity is over for both |

A sweep runs on every request. There's no grace period after the window; the client's own
memory covers late visitors (§8).

## 8. Client memory, local time, refresh

- **localStorage**, the caller's own data only: `lineKey`, own choice, `returnAt`,
  `windowEnd`, and whether this caller reached `in_call`. Never anything about the partner.
- **Local time (FR-R4):** the server sends `returnAt` as an epoch instant. The page formats
  it with `Intl.DateTimeFormat(undefined, {dateStyle:"full", timeStyle:"short",
  timeZoneName:"short"})`, so each browser shows its own zone. The window is shown as
  "from 10:17 PM to 10:32 PM CST".
- **Refresh:** on load, the page calls `/api/return/status` and renders it. If the server
  says `closed` but local memory says "chose Yes":
  - after `windowEnd`, without reaching a call: it shows the neutral outcome;
  - after a completed call: it shows "Call ended".
  - Before `windowEnd`, a `closed` can only mean the key was lost or the store was reset.
    It shows "We couldn't find your place on the line" (the same for every case).
- **Presence across refresh:** under the presence timeout, presence and any active ring
  survive. Longer, the caller is absent until the page is back, and the ring ends per §4.

## 9. Demo clock

- `lineNow = realNow + demoOffsetMs`; one offset for the whole server (single line).
  Persisted with the store.
- **Line time** applies to `returnAt`, `windowEnd`, the ring timeout, and deletion at window end.
- **Real time** applies to `choiceDeadline` and presence.
- Control label: **"DEMO — Advance to tomorrow's call time"**, with "Moves this test server's
  clock forward. Both callers must still choose Yes and come back." It's shown on
  `instructions` and `waiting` (Yes callers), and only when `DEMO_CONTROLS=1`. The banner is
  global, so in demo mode a No caller who reloads could infer a Yes caller advanced it;
  demo mode isn't privacy-preserving (requirements FR-R11).
- Banner on every page while `demoOffsetMs > 0`: "DEMO CLOCK +H h M m — not real time",
  plus "Reset demo clock".
- Local-time display uses line time, so the return time shown matches the demo clock, and
  the banner says so.

## 10. Failure modes

| Case | Behavior |
|---|---|
| One caller declines | The other sees `instructions`, then `waiting` until `windowEnd`, then the neutral outcome; identical to a no-show |
| One caller never returns | Same |
| Both present, worker down, or the line busy | Both stay on `waiting`; the attempt isn't used; it rings if the worker returns or the line frees before `windowEnd` |
| Ring starts in minute 14 | Can be answered within the ring timeout past `windowEnd`; the call continues until hang-up |
| Store unreadable or corrupt | Fail closed: return APIs answer 503, nothing rings, the first-call path still works |
| Server restart | Records reload; presence is empty until the next heartbeat (≤ 5 s); an active ring ends and restarts if both are present and the window is open |

## 11. Testing strategy

- **Unit (Node, injected clocks and config):** lifecycle, views, privacy rule, ring-once,
  start-only window, deletion timing, configuration.
- **API (route handlers in-process):** byte equality across partner choices, `closed`
  equality for No, unknown, and deleted keys, 404 when the demo is off, `409 line_busy`.
- **E2E (two Chrome windows, fake mic, mock STT, demo clock, two different browser time
  zones):** scenarios S1–S6 in `tasks.md`. The worker stays on the mock, so it's never billed.
- **Isolation:** `tests/test_isolation.py` plus grant inspection of `/api/return/answer`.

## 12. As built (2026-11-24)

| Area | Built | Files |
|---|---|---|
| Rules | Pure module, injected clocks: views, privacy-isolated `preRingView`, at most one ring attempt (`attemptUsed`, original `ringEndsAt`), start-only window, busy line or absent operator preserves the attempt, deletion timing | `client/lib/returnLogic.ts`; tests `client/tests/returnLogic.test.mts` (13) |
| Store | Line registry and presence in memory; pair records plus demo offset in `client/.data/return-calls.json` (gitignored), atomic write, one in-process lock, fail closed on a corrupt file (503) | `client/lib/returnStore.ts` |
| Routes | `/api/token` (adds `lineKey`, `callId`, `409 line_busy`), `/api/call/seen`, `/api/call/ended` (replaces a separate offer route: replies with `choose` or `closed`), `/api/return/status` (heartbeat), `/api/return/choose`, `/api/return/answer`, `/api/return/hangup`, `/api/demo/advance`, `/api/demo/reset`, `/api/demo/clock` (banner) | `client/app/api/**` |
| No `operator_unavailable` view | Removed: with the worker absent, the attempt isn't started and both stay on `waiting` (FR-R5a), so nothing is revealed | — |
| Client memory | Per-line records in `localStorage` keyed by line key; the tab's own line in `sessionStorage`; "Which caller are you?" when one profile holds several lines. The final outcome is stored and shown as stored, never recomputed from a clock. | `client/lib/returnMemory.ts` |
| UI | "Talk again?" with Yes/No and **Confirm choice**; local date, time, and zone plus "Come back using this browser."; waiting; one ring with Answer; "Call ended." / "The return window has closed." (was "Tonight's return window has closed.", changed 2026-11-30) / "Thanks. This line is closed."; demo control and banner | `client/app/ReturnPanel.tsx`, `client/app/page.tsx` |
| A refresh during a first call | Counts as that caller's hang-up (the call can't survive a reload), so the offer follows if the server saw both connected | `client/app/page.tsx` |
| Return call end | Either hang-up deletes the record; the other caller's in-call status poll sees `closed` and ends too | `/api/return/hangup`, `client/app/page.tsx` |
| Demo off | All three demo endpoints (`clock`, `advance`, `reset`) return 404; `clock` originally returned 200 with `enabled:false` and was corrected to match FR-R11 | `client/app/api/demo/*` |
| Store path | Fixed at `client/.data/return-calls.json`; an environment override was removed because it made the production build trace the whole project | `client/lib/returnStore.ts` |
| Crash-state message (2026-11-30) | On an occupied line, the token route answers `503 operator_unavailable` (page: "Operator unavailable") when a line holder's page has reported the worker heartbeat stopping and the listed worker joined before that report. Otherwise it answers `409 line_busy`. The report only changes the message: it frees no slot and grants nothing, so a false report can't open the line. Slot cleanup is unchanged (stale callers still leave after 20 s). Between a crash and a holder noticing it (up to about 10 s), a new caller can still see "line busy". | `client/app/api/call/operator-lost/route.ts`, `client/lib/returnStore.ts`, `client/lib/livekit.ts`, `client/app/api/token/route.ts`, `client/app/page.tsx` |
| Phone-width UI (2026-11-30) | Audio check collapsed behind a `<details>` control; 44 px touch targets for the choice rows, small buttons and the ringer row; readable demo-clock reset; tagline "Talk before you trade profiles." | `client/app/page.tsx`, `client/app/globals.css` |

## 13. Stale presence (specified 2026-11-30; not built)
The phone-width walkthrough found this. A partner chose Yes and closed the tab less than the
presence timeout before the window opened. The server still counted them present, so the
waiting caller's line rang alone for 45 s and then closed 15 s earlier than after a decline. A
decliner can never cause a ring, so the ring told the waiting caller the partner chose Yes.
- **Before the ring (FR-R5b).** Add a per-caller `checkedInAt` (real ms, memory only, like
  presence), set by a status poll that arrives *after* the window opened in line time. The ring
  condition becomes: both Yes, both `checkedInAt` within the presence timeout, window open,
  line free, operator present. A heartbeat recorded before the window opened never sets it.
  With the demo clock, "after the window opened" means after the advance moved line time past
  `returnAt`. Nothing new is stored on disk (NFR-R1 unchanged).
- **After the ring starts (FR-R5c).** A ring no longer ends early when a caller goes absent. It
  ends at its original `ringEndsAt` unless both answer. The remaining caller then gets
  `closed`, and the client shows "The return window has closed." The ring itself still reveals
  mutual opt-in; that limit is documented, not hidden.
- **Tests to add:** AT-R23 and AT-R24 (tasks.md), plus walkthrough cases S7 and S8.