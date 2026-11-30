# Return Call — Requirements (Milestone 2 prototype)

> Status: **approved 2026-11-24 (decisions §7, §8); implementation in progress.** Drafted 2026-11-23 in the same
> Vibe/Autopilot session as milestone 1. Revised 2026-11-24 with the author's decisions (§7).
> Builds on `.kiro/specs/anonymous-call/` (two-room isolation, fail-closed redaction). It's the
> smallest slice of the brief's "private notes and yes/no choices; mutual preference matching":
> one return call for one pair.

## 1. Purpose

After a first anonymous call, either caller can privately choose to talk again. A return
call starts only if **both** chose yes and **both** come back during the arrival window.
Neither caller learns the other's choice except through the call itself happening.

## 2. Scope

In scope: one pair, one return call, on the existing single line. Private choice; identical
instructions for every "yes"; the return time in each caller's local time zone; an arrival
window; short-lived presence; one ring on mutual yes plus mutual presence; an identical
outcome for a decline and a no-show; refresh restores the caller's own state; temporary
storage deleted when the opportunity is over; a clearly labeled demo clock for judges.

Out of scope unless §8 decides otherwise: cohorts and matching across many pairs, more than
one return call, notifications (email/SMS/push), accounts, and a reveal.

## 3. Terms

- **First call:** a milestone-1 call in which the server itself observed both callers
  connected at the same time.
- **Hang-up time:** the moment the server records the first call as ended. It's recorded
  once, when either caller leaves.
- **Caller ID:** an opaque value derived from a random secret held only by that caller's
  browser (the line key). The store keeps only the derived ID (a SHA-256 hash), never the key.
- **Pair ID:** a random opaque value, not derived from the caller IDs.
- **Arrival window:** the period, starting at the return time, during which a return call can
  **start**.
- **Present:** the caller's return page has sent a heartbeat within the presence timeout.
- **Neutral outcome:** the single message a Yes caller sees when no return call starts.

## 4. Functional requirements

**FR-R1 — Offer only after a real first call.** The choice is offered after any first call
in which the server itself observed both callers connected together, with no minimum length.
Time spent waiting alone doesn't qualify, and a client's claim isn't enough. One pair per
call. A pick-up while the line is occupied (a first call in progress, or a return call
ringing or connected) is answered "line busy" and never paired.

**FR-R2 — Private choice within 30 minutes.** After hang-up, each caller sees "Talk again?"
with Yes and No. The caller can change the selection freely until they press **Confirm
choice**. Only the confirmed choice is sent to the server, and it's final. The choice is stored
against that caller's ID. No confirmed choice within the choice period counts as No. Default:
30 minutes after hang-up, configurable.

**FR-R3 — Identical instructions for every Yes (security-critical).** Every caller who chooses
Yes receives the same instructions regardless of the other caller's choice or whether they've
chosen. That means the same return time, arrival window, and wording, the same response shape
and size, and no partner-dependent delay. Until a ring, nothing a Yes caller can see or
measure differs because of the partner's choice or presence.

**FR-R4 — Return time in local time.** The return time is 24 hours after hang-up by default
(configurable), identical for both callers. Each caller sees it as an exact date and time in
their own browser's time zone, with the zone shown (e.g. "Tue Nov 25, 10:17 PM CST"), next
to the line **"Come back using this browser."** The server sends one instant; only the
display differs by browser. Returning works only in the same browser profile (§8, Q2).

**FR-R5 — At most one ring attempt per pair (security-critical).** A pair gets at most one
ring attempt. It starts only when both have chosen Yes, both are present, the arrival window
is open, and the line is free with the relay worker present. Refreshes and repeated status
checks resume the same attempt with its original timeout; they never start a new one. When
the attempt expires without both answering, it's finished for good: no second ring. Before
the attempt starts, with only one caller present, or with any choice other than Yes, nothing
rings and nothing about the partner is shown.

**FR-R5a — Busy line preserves the attempt.** If another call occupies the line, or the relay
worker is absent, when both are present inside the window, the pair's attempt isn't
started or used up. Both keep seeing the ordinary waiting view, so nothing is revealed. The
line rings if it frees up while both are still present and the window is open.

**FR-R6 — The window governs the start, not the length.** The ring attempt may start only
before the arrival window ends. Once it has started inside the window, answering is allowed
until its timeout even if that passes the window end (e.g. a ring started in minute 14). Once connected, the
conversation lasts until a caller hangs up, unaffected by the window. Example: both connect
in minute 14 of a 15-minute window and talk for as long as they like.

**FR-R7 — Decline and no-show look identical.** A Yes caller who returns alone sees the
same thing whether the other caller declined, never chose, chose Yes but didn't return, or
left: waiting until the window ends, then the neutral outcome, **"The return window has
closed."** (wording changed by the author on 2026-11-30, from "Tonight's return window has closed."). The neutral outcome appears at the window end, never earlier. A Yes caller who comes back after the window sees the
same neutral outcome.
*Scope as verified (2026-11-30):* this holds when the other caller never checks in during the
window. A partner who leaves just before or during the window is covered by FR-R5b and FR-R5c,
which are specified but not yet built.

**FR-R5b — Fresh check-in before any ring (stale presence, partner leaves before the ring).**
A heartbeat can outlive the page that sent it: a tab closed less than the presence timeout
(15 s) before the window opens still counts as present, so today the line can ring for a
caller who is gone. That ring would tell the waiting caller the partner chose Yes. Rule: the
ring attempt may start only after **both** callers' open pages have sent a fresh
acknowledgment *after the arrival window opened*, each still within the presence timeout.
A heartbeat from before the window opens never counts. Without both acknowledgments nothing
rings, and the waiting caller sees exactly the decline flow (FR-R7): waiting until the window
end, then the neutral outcome, with the same copy, timing, and controls.

**FR-R5c — Partner leaves after the ring starts (documented limit, neutral ending).** Once
the ring starts, both callers have learned that the other chose Yes and checked in; that
can't be taken back, and the product doesn't claim otherwise. If either caller leaves or
doesn't answer, the ring is **interrupted**: it keeps its original timeout (it doesn't end
early when the partner leaves, so its length reveals nothing about *how* it ended), and the
remaining caller then sees the neutral outcome, "The return window has closed.", with the
same controls as FR-R7. The attempt is used (FR-R5); there is no second ring.

**FR-R8 — No callers.** A caller who chooses No sees a closing message, never learns the
other's choice, and can't join the return call.

**FR-R9 — Return call path.** Answering issues credentials for the same two-room, fail-closed
pipeline as milestone 1, with identical token grants, only while the relay worker is present.
Without the worker the attempt doesn't start (FR-R5a).

**FR-R10 — Refresh restores the caller's own state.** A refresh while choosing, after
choosing, waiting, ringing, or in the return call restores that caller's own state. It never
reveals anything about the partner. Presence survives a refresh shorter than the presence
timeout. A longer gap makes the caller absent until the page is back.

**FR-R11 — Labeled demo clock (judges).** Behind an explicit server flag (`DEMO_CONTROLS=1`,
off by default), return screens show a control labeled **"DEMO — Advance to tomorrow's call
time"**. It moves a server-side demo clock forward so the pair's arrival window opens now.
- While the clock is advanced, every page shows a persistent banner ("DEMO CLOCK
  +23 h 58 m — not real time") and a "Reset demo clock" control.
- It's shown to callers who chose Yes, on the instructions and waiting views.
- *Demo-mode limitation:* the demo clock is global to the test server, and its banner is
  visible on every page. So in demo mode, a No caller who reloads may infer that a Yes caller
  advanced it. Demo mode is for judging and isn't privacy-preserving.
- It exercises the same rules: both must have chosen Yes and both must be present for the
  single ring. The window still governs the start. Decline and no-show still look identical.
- The choice period stays on real time, so advancing can't cut short the other caller's
  decision.
- With the flag off, nothing is rendered and the demo endpoints return 404.

## 5. Non-functional requirements

**NFR-R1 — Temporary, minimal storage (approved 2026-11-24).** An exception to milestone 1's
NFR-2, limited to the minimum needed to reconnect the pair:
- **Stored:** pair ID; the two caller IDs; each caller's private choice; the choice deadline;
  the return time; the arrival-window end; the record's expiry; and transient call-state fields
  while ringing or connected (ring start, answered flags).
- **Never stored:** audio, transcripts, detector output, contact details, spoken identifiers,
  nicknames, IP addresses, or browser fingerprints.
- Presence is kept in memory only, and expires after the presence timeout.

**NFR-R2 — Delete when the opportunity is over.** The return record is deleted:
- at the choice deadline, if neither caller chose Yes;
- otherwise at the arrival-window end, if no call has started;
- otherwise when the return call ends.

Deletion timing must not reveal a choice:
- While any caller chose Yes, the record survives until the window end or the end of the
  call, whatever the partner chose.
- The server answers a No caller's key, an unknown key, and a deleted record's key with the
  same reply. So a No caller can't observe whether the record still exists.

**NFR-R3 — Credential handling.** Line keys are 256-bit random values. They're held only by
the caller's browser and sent only to the return API, and never stored or logged on the
server. A key authorizes actions for its own caller only.

**NFR-R4 — Configurable timing.** These are configurable server settings: choice period
(default 30 min after hang-up), return delay (default 24 h after hang-up), arrival window
(default 15 min), ring timeout (default 45 s), and presence timeout (default 15 s). Each
change is applied to new pairs only; existing pairs keep the timing they were created with.

**NFR-R5 — Milestone-1 invariants carry over unchanged.** Fail-closed audio, token-grant
isolation, no unredacted relay outside the explicit local flag, no billable calls without
authorization, and honest claims all apply.

**NFR-R6 — Honest claims.** The flow avoids revealing a caller's choice through the return
mechanism. It doesn't make anyone anonymous. Voice, conversation content, and timing outside
the app remain possible clues.

## 6. Acceptance criteria

- **AC-R1** A Yes caller's replies and screens are identical, byte for byte for the same
  clock, whether the partner chose Yes, No, or nothing.
- **AC-R2** The line rings once, only when both chose Yes and both are present inside the
  window. A refresh doesn't start a second ring.
- **AC-R3** A decline and a no-show give the lone returning Yes caller the same views, at the
  same times, with the same bytes.
- **AC-R4** A ring that starts in the last minute of the window can be answered, and the
  conversation continues past the window end.
- **AC-R5** Each caller sees the exact return time in their own time zone. Both are the same instant.
- **AC-R6** Refreshing restores the caller's own state in every phase. A mutual-yes pair still connects.
- **AC-R7** The demo control is labeled, flag-gated, and off by default. It exercises the
  same rules (AC-R1–R4).
- **AC-R8** The store holds only the NFR-R1 fields. Records are deleted per NFR-R2, at times
  that don't reveal a choice.
- **AC-R9** The return call passes the milestone-1 isolation suite with identical grants.
- **AC-R10** The timing settings in NFR-R4 change behavior for new pairs.

## 7. Author decisions (2026-11-24)

| Decision | Recorded in |
|---|---|
| Temporary storage of the minimum needed to reconnect: opaque caller and pair IDs, private choices, scheduled time, expiry. Short-lived presence. No audio, transcripts, contact details, or spoken identifiers. Delete when the opportunity is over. | NFR-R1, NFR-R2 |
| Choose within 30 min after hang-up; return 24 h after the first call ends; 15-min arrival window; all configurable | FR-R2, FR-R4, NFR-R4 |
| Exact return time in each caller's local time zone | FR-R4 |
| The arrival window governs when the call can start; a pair connecting in minute 14 still gets their conversation | FR-R6 |
| Same instructions for every Yes; ring once on mutual opt-in plus mutual presence; refresh restores own state; decline and no-show identical; demo clock exercises the same rules | FR-R3, FR-R5, FR-R7, FR-R10, FR-R11 |

## 7a. Author decisions (2026-11-30)
| Decision | Recorded in |
|---|---|
| Stale presence, partner leaves before the ring: require a fresh acknowledgment from both callers after the window opens; without both, the waiting caller sees the decline flow | FR-R5b |
| Stale presence, partner leaves after the ring starts: the ring has already signaled mutual opt-in; document that limit and give the interrupted ring a neutral ending | FR-R5c |
| Until FR-R5b and FR-R5c are built and retested, the decline-equals-no-show claim is scoped to a partner who never checks in during the window | FR-R7 |
| Neutral outcome wording: "The return window has closed." | FR-R7 |
| A new caller on an occupied line sees "Operator unavailable" when the worker is down (even if the crashed call still holds the line) and "The line is busy right now" when the worker is healthy | design §12 |

## 8. Open questions: all settled (author, 2026-11-24)

| # | Question (verbatim from the draft) | Decision |
|---|---|---|
| 1 | Approve the NFR-2 exception in NFR-R1 (metadata-only persistence)? | Approved, narrowed to the NFR-R1 fields |
| 2 | Should a caller be able to return on a different device? That needs a short return code shown once, which is a second credential to protect. Not in this draft. | Same browser profile for the prototype. Show "Come back using this browser" alongside the caller's local return time (FR-R4). |
| 3 | Should a caller be able to change a choice before the deadline? Not in this draft. | The submitted choice is final. The caller can change the selection until they press Confirm choice (FR-R2). |
| 4 | Minimum first-call length before the offer appears (e.g. 60 s)? Not in this draft. | Offer after any server-confirmed two-person connection. Time spent waiting alone doesn't qualify (FR-R1). |
| 5 | The single line: a return call and a new first call can't run at the same time. Is "line busy" acceptable for the demo, or should rooms be per call (worker change)? | Line busy is fine for the demo. If another call occupies the line, the pair's ring attempt is preserved, and they can still ring if the line frees up while both are present and the window is open (FR-R5a). |
| 6 | The neutral outcome wording. Proposed: "The other line didn't pick up tonight." | "Tonight's return window has closed." (FR-R7). Changed 2026-11-30 to "The return window has closed." |

**Ring rule (author, 2026-11-24):** at most one ring attempt per pair; both chose Yes and are
present when it starts; refreshes and status checks resume the same attempt with its original
timeout; a ring started in minute 14 can be answered after the window closes; once it expires,
the attempt is finished (FR-R5, FR-R6).

**Same-profile note (implementation):** browser storage is shared by every tab of one profile.
To let a tester run both callers in one profile, the browser keeps each line separately, and
each tab remembers which line it is. A new tab with more than one line asks "Which caller are
you?" by the nickname the tab itself stored. Nicknames stay in the browser, never on the server.