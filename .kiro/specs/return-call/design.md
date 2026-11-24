# Return Call — Design (draft for review)

> Implements `requirements.md` (FR-R#, NFR-R#, AC-R#). Draft, not approved, nothing built.
> Reuses milestone 1 unchanged for the audio path: two-room token grants, the relay worker,
> fail-closed redaction, and the operator-presence check. Everything new lives in the Next.js
> server (API routes plus one small server-only store) and the client page.

## 1. Overview

```
first call (milestone 1)            choice                 return window
  token route ──► call record ──► /api/return/choose ──► /api/return/status (poll + heartbeat)
  (line busy,     (2 callers,       (yes/no, constant       ├─ waiting     (identical for every Yes)
   line keys)      seen together)    response)              ├─ ringing     (only if both yes + both present)
                                                            ├─ in_call     (/api/return/answer mints tokens)
                                                            └─ ended       (neutral, at window end)
```

The server decides every state. The client only renders what `/api/return/status` returns,
so the client can't infer anything the server doesn't send.

## 2. Components

| Component | Where | Role |
|---|---|---|
| Call registry | `client/lib/returnStore.ts` (server only) | The current first call (two slots), line-key hashes, "seen together" flag |
| Pair store | same module; JSON file `client/.data/return-calls.json` (gitignored), atomic write | Pairs, choices, schedule, demo offset (NFR-R1 fields only) |
| Presence | in-memory map in the same module | `lastSeen` per line-key hash; never persisted |
| Clock | `client/lib/clock.ts` | `realNow()` and `lineNow() = realNow() + demoOffset`. Every rule names which one it uses. Tests inject both. |
| API routes | `client/app/api/return/*`, `client/app/api/demo/*` | §5 |
| Return UI | `client/app/page.tsx` plus a small `ReturnPanel` component | Renders server state only |

The worker isn't changed. The return call uses the same rooms and grants (§7).

## 3. Data model (complete list of stored fields, NFR-R1)

```ts
type Choice = "yes" | "no";              // absent = not chosen yet
interface Pair {
  pairId: string;                        // random, not derived from identities
  keyHashes: [string, string];           // sha256(lineKey), one per caller
  nicknames: [string, string];           // chosen pseudonyms, display only
  choices: [Choice | null, Choice | null];
  firstCallStartedAt: number;            // real ms
  firstCallEndedAt: number;              // real ms
  choiceDeadline: number;                // real ms (= ended + 30 min); never demo time
  scheduledAt: number;                   // line ms (= startedAt + 24 h, floored to the minute)
  windowEnd: number;                     // line ms (= scheduledAt + 15 min)
  ringingSince: number | null;           // line ms, while ringing
  answered: [boolean, boolean];
  callEndedAt: number | null;            // line ms, return call ended
  purgeAt: number;                       // line ms, see §8
}
interface StoreFile { pairs: Pair[]; demoOffsetMs: number }
```

Nothing else is written: no IPs, no user agents, no audio, no transcripts, no detector
output. The store file is gitignored and outside `public/`.

## 4. Pair lifecycle (server state machine)

```
                     both seen together            hang-up (either)
  [call open] ─────────────────────► [connected] ─────────────────► [choosing]
                                                                      │  choices recorded
                                                                      ▼
                           lineNow ≥ scheduledAt              [scheduled]
                    ┌────────────────────────────────────────────┘
                    ▼
               [window open] ── both yes AND both present AND operator present ──► [ringing]
                    ▲   │                                                            │
                    │   └── lineNow ≥ windowEnd ──► [ended: neutral]                 │
                    │                                                                │
                    └── ring timeout (45 s) or either absent ◄───────────────────────┤
                                                                                     │ both answered
                                                                              [in_call] ──► [ended: completed]
```

- A choice missing at `choiceDeadline` (real time) becomes "no" internally. Nothing is sent
  to the partner when that happens.
- The pair moves to `window open` / `ringing` / `ended` the same way regardless of the
  choices. Only the **ring condition** reads both choices, and only inside the window.

## 5. API

All routes are `POST` with JSON and `Authorization: Bearer <lineKey>`, except the demo routes,
which need no key. Every reply includes `lineNow` and `demo: {enabled, offsetMs}` so the
banner always reflects the server.

| Route | When | Reply (shape is fixed per view) |
|---|---|---|
| `/api/token` (existing, extended) | pick-up | Existing fields plus `lineKey` (first call only). Third caller during an open call: `409 line_busy`. |
| `/api/call/seen` | every 5 s while connected (first call) | `{ok:true}`. The server checks LiveKit (RoomService) and marks the call `connected` once both identities are in the playout room together. Rate-limited to one LiveKit query per call per 5 s. |
| `/api/return/offer` | after hang-up | `{view:"choose", deadline}` if the call was `connected`, else `{view:"none"}` |
| `/api/return/choose` | Yes or No pressed | Yes: `{view:"instructions", scheduledAt, windowMinutes, partnerNickname}`. No: `{view:"closed"}`. **Built only from the caller's own record and the pair schedule.** |
| `/api/return/status` | every 5 s on any return screen (doubles as the presence heartbeat) | One of the views in §6 |
| `/api/return/answer` | Answer pressed while `ringing`, or a reconnect during `in_call` | Milestone-1 `callerTokens()` output, only when the view is `ringing` or `in_call`, the operator is present, and the key matches |
| `/api/demo/advance` | demo button | `404` unless `DEMO_CONTROLS=1`. Sets `demoOffsetMs` so that `lineNow = scheduledAt` for the caller's pair (never moves the clock backward). Needs the caller's key, so it only works for a real pair. |
| `/api/demo/reset` | demo button | `404` unless enabled. `demoOffsetMs = 0`. |

## 6. Views returned by `/api/return/status`, and the privacy rule

| View | Shown to | Condition | Reveals about the partner |
|---|---|---|---|
| `choose` | caller who hasn't chosen | `realNow < choiceDeadline` | nothing |
| `instructions` | Yes caller | `lineNow < scheduledAt` | nothing |
| `waiting` | Yes caller | window open, not ringing | nothing |
| `operator_unavailable` | Yes caller | both yes, both present, no operator | that a call could happen (see the note below) |
| `ringing` | Yes caller | both yes, both present, operator present | mutual yes (by design) |
| `in_call` | Yes caller | both answered | mutual yes |
| `ended_neutral` | Yes caller | `lineNow ≥ windowEnd` with no completed call | nothing |
| `ended_completed` | Yes caller | the return call took place | already known |
| `closed` | No caller, or a caller whose deadline passed without a choice | always | nothing |

**Privacy rule (FR-R3, FR-R7).** Code that builds `instructions`, `waiting` and
`ended_neutral` may read only the caller's own fields, the schedule, and `lineNow`. It must
not read the partner's choice or presence. It's implemented as a separate function with no
access to the partner's half of the record, and a unit test enforces that (AT-R2). The ring
check is the only place that reads both halves, and it emits only `ringing`.

`operator_unavailable` note: this view does reveal mutual yes and presence. That's the same
information a ring would reveal, so it's acceptable. It also stops a mutual pair from
waiting silently with the worker down.

Timing: every view is computed in constant time from one record read. `choose` writes the
choice and replies without waiting for, or touching, the partner's record state. The neutral
outcome appears at `windowEnd` for everyone; there's no early end on decline.

## 7. Return call audio path

`/api/return/answer` calls the existing `callerTokens(nickname)`. Grants are unchanged:
ingest `canPublish=true, canSubscribe=false`; playout `canPublish=false, canSubscribe=true,
canPublishData=false`. It requires `operatorPresent()`. The worker sees two ordinary callers
in the same rooms, so redaction, fail-closed holds, and isolation are identical to milestone
1. While the return call is `in_call`, the token route answers new first-call pick-ups with
`409 line_busy` (single line, open question 5).

## 8. Presence, refresh, and timeouts

- **Heartbeat:** `/api/return/status` updates `lastSeen[keyHash] = realNow()` in memory.
  Present means `realNow() − lastSeen ≤ 15 s`. Presence is never written to disk.
- **Refresh:** the line key is in `localStorage["deadline.lineKey"]`. On load the page calls
  `/api/return/status` and renders the returned view: choosing, waiting, ringing, or in call.
  - A refresh under 15 s keeps presence, so a ring in progress continues.
  - In `in_call`, the page calls `/api/return/answer` again for fresh tokens. The tokens use
    the milestone-1 identity scheme, so the reconnect path is unchanged.
- **Ring timeout:** if `ringingSince` is older than 45 s without both answers, or either
  caller drops out, the pair goes back to `window open`. Both see `waiting`.
- **Server restart:** pairs reload from the file; presence starts empty, and callers reappear
  on their next heartbeat (≤ 5 s).
- **Purge:** `purgeAt = min(windowEnd, callEndedAt) + 10 min` (line time). A sweep on every
  request deletes expired pairs. After purge, a key gets `{view:"closed"}`.
- **Lost key** (site data cleared, other browser): the caller can't return and gets
  `{view:"none"}`. The instructions say so (open question 2).

## 9. Demo clock ("Advance to tomorrow")

- `lineNow = realNow + demoOffsetMs`, with one offset for the whole server (single line).
  It's stored in the store file so a restart doesn't silently undo it.
- **Uses line time:** `scheduledAt`, `windowEnd`, ring timeout, `purgeAt`.
- **Uses real time:** `choiceDeadline` and presence. So advancing can't expire the
  partner's choice, and it can't fake presence.
- The button appears on `instructions`, `waiting` and `closed` (identically for Yes and No
  callers) only when `DEMO_CONTROLS=1`, and only after the caller has chosen. Label:
  **"DEMO — Advance to tomorrow's call time"**, with a one-line explanation: "Moves this test
  server's clock forward. Both callers must still choose Yes and come back."
- While `demoOffsetMs > 0`, every page shows a yellow banner, "DEMO CLOCK +Hh Mm — not real
  time", with a "Reset demo clock" control.
- It never changes choices, presence, or the ring condition.

## 10. Failure modes

| Case | Behavior |
|---|---|
| One caller declines | The partner sees `instructions`, then `waiting`, then `ended_neutral` at `windowEnd`, identical to a no-show |
| One caller never returns | Same as above |
| Both return, operator down | `operator_unavailable` until it comes back or the window ends |
| Refresh while waiting | Same view restored; presence kept if under 15 s |
| Refresh while ringing | Ring continues if under 15 s; otherwise ring stops, then rings again when present |
| Store file unreadable or corrupt | Fail closed: return APIs answer 503, nothing rings, the first-call path still works. The broken file isn't deleted, for diagnosis. |
| Line key reused by a third browser | It acts as that caller (a bearer token). Out of scope beyond hashing and a short life; noted in NFR-R3 |

## 11. Testing strategy

- **Unit (Node, injected clocks):** the state machine, views, privacy rule, timeouts, purge,
  demo clock. These are fast and deterministic and cover most acceptance tests.
- **API (route handlers, in-process):** response equality across partner choices, 404 when
  the demo is off, `409 line_busy`, key checks.
- **E2E (two Chrome windows, fake mic, mock STT, demo clock):** the full flow for each
  scenario in `tasks.md`. The worker stays on the mock, so it's never billed.
- **Isolation:** rerun `tests/test_isolation.py` plus a return-call variant (identical grants).
- **Live (optional, authorized only):** one mutual-yes return call on real STT, if the author
  wants it.
