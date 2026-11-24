# Return Call — Requirements (Milestone 2 prototype)

> Status: **requirements under review; nothing implemented.** Drafted 2026-11-23 in the same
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

**FR-R1 — Offer only after a real first call.** The choice is offered only for a call in which
the server observed both callers connected together. A client's claim isn't enough. One pair
per call. A third pick-up during an open call is answered "line busy" and never paired.

**FR-R2 — Private choice within 30 minutes.** After hang-up, each caller sees "Talk again?"
with Yes and No. The choice is stored against that caller's ID. No choice within the choice
period counts as No. Default: 30 minutes after hang-up, configurable.

**FR-R3 — Identical instructions for every Yes (security-critical).** Every caller who chooses
Yes receives the same instructions regardless of the other caller's choice or whether they've
chosen. That means the same return time, arrival window, and wording, the same response shape
and size, and no partner-dependent delay. Until a ring, nothing a Yes caller can see or
measure differs because of the partner's choice or presence.

**FR-R4 — Return time in local time.** The return time is 24 hours after hang-up by default
(configurable), identical for both callers. Each caller sees it as an exact date and time in
their own browser's time zone, with the zone shown (e.g. "Tue Nov 25, 10:17 PM CST"). The
server sends one instant; only the display differs by browser.

**FR-R5 — Ring once, on mutual yes and mutual presence (security-critical).** During the
arrival window, the line rings once, for both callers together, as soon as both chose Yes
and both are present. A ring is never duplicated: a refresh during a ring continues the same
ring, it doesn't start another. Before the window, with only one caller present, or with any
choice other than Yes, nothing rings and nothing about the partner is shown.
*Interpretation to confirm:* if a ring goes unanswered within the ring timeout, or a caller
leaves while it rings, the ring ends. A new ring starts only if both are present again while
the window is still open.

**FR-R6 — The window governs the start, not the length.** A return call may start (ring)
only before the arrival window ends. Once ringing has started inside the window, answering
is allowed until the ring timeout even if that passes the window end. Once connected, the
conversation lasts until a caller hangs up, unaffected by the window. Example: both connect
in minute 14 of a 15-minute window and talk for as long as they like.

**FR-R7 — Decline and no-show look identical.** A Yes caller who returns alone sees the
same thing whether the other caller declined, never chose, chose Yes but didn't return, or
left: waiting until the window ends, then the neutral outcome. The neutral outcome appears
at the window end, never earlier. A Yes caller who comes back after the window sees the
same neutral outcome.

**FR-R8 — No callers.** A caller who chooses No sees a closing message, never learns the
other's choice, and can't join the return call.

**FR-R9 — Return call path.** Answering issues credentials for the same two-room, fail-closed
pipeline as milestone 1, with identical token grants, only while the relay worker is present.
If both are present but the worker isn't, the line doesn't ring. Both see "Operator
unavailable, holding your place" while the window lasts.

**FR-R10 — Refresh restores the caller's own state.** A refresh while choosing, after
choosing, waiting, ringing, or in the return call restores that caller's own state. It never
reveals anything about the partner. Presence survives a refresh shorter than the presence
timeout. A longer gap makes the caller absent until the page is back.

**FR-R11 — Labeled demo clock (judges).** Behind an explicit server flag (`DEMO_CONTROLS=1`,
off by default), return screens show a control labeled **"DEMO — Advance to tomorrow's call
time"**. It moves a server-side demo clock forward so the pair's arrival window opens now.
- While the clock is advanced, every page shows a persistent banner ("DEMO CLOCK
  +23 h 58 m — not real time") and a "Reset demo clock" control.
- It's available identically to Yes and No callers once they've chosen.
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

## 8. Open questions (original wording; status after the decisions in §7)

| # | Question (verbatim from the draft) | Status | Recommendation |
|---|---|---|---|
| 1 | Approve the NFR-2 exception in NFR-R1 (metadata-only persistence)? | **Settled**: approved, narrowed to the fields above | — |
| 2 | Should a caller be able to return on a different device? That needs a short return code shown once, which is a second credential to protect. Not in this draft. | Open | No for the prototype. Same browser only, stated plainly in the instructions. |
| 3 | Should a caller be able to change a choice before the deadline? Not in this draft. | Open | No. The choice is final once submitted. |
| 4 | Minimum first-call length before the offer appears (e.g. 60 s)? Not in this draft. | Open | No minimum for the prototype. The server-observed connection (FR-R1) is the requirement. |
| 5 | The single line: a return call and a new first call can't run at the same time. Is "line busy" acceptable for the demo, or should rooms be per call (worker change)? | Open | "Line busy" for the demo. Per-call rooms later. |
| 6 | The neutral outcome wording. Proposed: "The other line didn't pick up tonight." | **Partly settled**: decline and no-show must look identical (FR-R7); only the wording remains | "The other line didn't pick up tonight." |
