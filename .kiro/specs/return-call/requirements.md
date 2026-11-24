# Return Call — Requirements (Milestone 2, draft for review)

> Status: **draft, not approved, nothing implemented.** Written 2026-11-23 from the author's
> request, in the same Vibe/Autopilot session as milestone 1. The author reviews these
> requirements before any implementation, as with milestone 1. Builds on
> `.kiro/specs/anonymous-call/` (two-room isolation, fail-closed redaction pipeline). Ties
> to the brief's "private notes and yes/no choices; mutual preference matching": this is the
> smallest slice of that, one return call for one pair.

## 1. Purpose

After a first anonymous call, either caller can privately choose to talk again. A return
call happens at a scheduled time only if **both** chose yes and **both** come back. Neither
caller learns the other's choice except through the call itself happening.

## 2. Scope

In scope: one pair, one return call, on the existing single line. Private choice; identical
return instructions for every "yes"; a scheduled return window; presence; ringing only on
mutual yes plus mutual presence; a neutral outcome otherwise; surviving a browser refresh;
a clearly labeled judges' demo control that advances the clock.

Out of scope: cohorts and matching across many pairs, more than one return call, changing a
submitted choice, returning on a different device, notifications (email/SMS/push),
accounts, and a reveal. Each is listed in §8 so it isn't silently assumed.

## 3. Terms

- **First call:** a milestone-1 call in which both callers were connected together.
- **Line key:** a random secret issued to each caller's browser at pick-up. It's the
  caller's only credential for the return call. Stored in the browser; the server keeps only
  a hash.
- **Return window:** the period starting at the scheduled time during which both callers
  must be present (default 15 minutes).
- **Present:** the caller's return page is open and has sent a heartbeat within the
  presence timeout (default 15 s).
- **Neutral outcome:** the single message shown when a return call doesn't happen, used
  for every reason the other caller is missing.

## 4. Functional requirements

**FR-R1 — Offer only after a real first call.** The choice is offered to a caller only for a
call in which the server itself observed both callers connected at the same time. A
client's claim isn't enough. One pair per call; a third pick-up during a call gets a
"line busy" state and is never paired.

**FR-R2 — Private choice.** After hang-up, each caller sees "Talk again?" with Yes and No.
The choice is stored server-side against that caller's line key. Not choosing by the choice
deadline (default 30 minutes after the call ends, real time) counts as No. A submitted choice
is final.

**FR-R3 — Identical return instructions for every Yes (security-critical).** Everyone who
chooses Yes receives the same instructions (time, window length, "come back on this browser")
regardless of the other caller's choice or whether they have chosen. That means the same
content, the same response shape and size, and no delay that depends on the partner. Until
a ring, nothing a Yes caller can see or measure differs because of the partner's choice or
presence.

**FR-R4 — Neutral for No.** A caller who chooses No sees a closing message and never
learns the other's choice. They can't join the return call.

**FR-R5 — Scheduled time.** The return call is scheduled when the first call ends,
independent of either choice: by default 24 hours after the first call began, rounded down
to the minute. Both callers who choose Yes see the same time.

**FR-R6 — Ring only on mutual yes and mutual presence (security-critical).** During the
return window, the line rings for both callers only when both chose Yes and both are
present at the same time. Before the window, or with only one present, nothing rings and
nothing about the partner is shown.

**FR-R7 — Neutral outcome at window end.** If the window closes without a call, every Yes
caller sees the same neutral message, whether the partner declined, never chose, didn't
return, or left. The message appears at the **window end**, never earlier, so its timing
doesn't reveal a decline. A Yes caller who arrives after the window sees the same message.

**FR-R8 — Answering and the call itself.** When ringing, each caller answers or ignores it.
Answering mints credentials for the same two-room, fail-closed pipeline as milestone 1, with
identical token grants. If either caller stops being present or doesn't answer within the
ring timeout (default 45 s), the ring stops and both return to waiting while the window
lasts.

**FR-R9 — Browser refresh.** A refresh while choosing, waiting, ringing, or in the return
call restores that caller's state from the line key without losing their place. Presence
survives a refresh shorter than the presence timeout. A longer gap makes the caller absent
until the page is back.

**FR-R10 — Operator absent.** If the relay worker isn't running when both are present, the
line doesn't ring. Both see "Operator unavailable, holding your place", and the window
continues. Credentials are never issued without the operator, as in milestone 1.

**FR-R11 — Demo control: "Advance to tomorrow" (judges).** Behind an explicit server flag
(`DEMO_CONTROLS=1`, off by default), every return screen shows a control labeled
"DEMO — Advance to tomorrow's call time". It moves a server-side demo clock forward so that
the pair's return window opens now. It must:
- be clearly labeled as a demo, with a persistent banner while the clock is advanced
  ("DEMO CLOCK +23 h 58 m — not real time") and a "Reset demo clock" control;
- be available identically to Yes and No callers once they've chosen, so its presence
  reveals nothing;
- change only the return schedule. The choice deadline stays on real time, so advancing
  can't close the partner's choice early;
- leave every other rule in force. Both callers must still have chosen Yes and must both be
  present for the line to ring.

When the flag is off, the control isn't rendered and its endpoint returns 404.

## 5. Non-functional requirements

**NFR-R1 — Minimal, content-free state.** The return call needs state that outlives the
first call, which milestone 1's NFR-2 ("no persistence") didn't allow. This milestone
permits only call metadata: pair id, line-key hashes, choices, nicknames for display,
scheduled time, demo clock offset, and timestamps. Never audio, transcripts, detector
output, IP addresses, or browser fingerprints. Presence lives in memory only. **This is an
exception to NFR-2 that needs the author's explicit approval.**

**NFR-R2 — Retention.** A pair's record is deleted 10 minutes after its return window
closes, or after the return call ends, whichever is first. The deletion time doesn't depend
on either choice.

**NFR-R3 — Credential handling.** Line keys are 256-bit random values, sent only over the
return API, stored server-side as SHA-256 hashes, and never logged. A key only authorizes
actions for its own caller.

**NFR-R4 — Milestone-1 invariants carry over unchanged.** Fail-closed audio, token-grant
isolation, no unredacted relay outside the explicit local flag, no billable calls without
authorization, and honest claims all apply to the return call.

**NFR-R5 — Honest claims.** The return call doesn't make anyone anonymous. It only avoids
revealing the other caller's choice through the return flow itself. Voice, conversation
content, and timing outside the app remain possible clues.

## 6. Acceptance criteria

- **AC-R1** A Yes caller's responses and screens are identical, byte for byte apart from
  their own key and the clock, whether the partner chose Yes, No, or nothing.
- **AC-R2** The line rings only when both chose Yes and both are present inside the window.
- **AC-R3** When one caller declines, the other sees the neutral outcome exactly at window
  end, identical to the no-show case.
- **AC-R4** When one caller chooses Yes but never returns, the other sees the same neutral
  outcome at the same time.
- **AC-R5** Refreshing while waiting, ringing, or in the return call restores the caller's
  state, and a mutual-yes pair still connects.
- **AC-R6** The demo control is labeled, flag-gated, and absent by default. It opens the
  window early but never rings without both Yes choices and both callers present.
- **AC-R7** The return call passes the milestone-1 isolation suite with identical grants.
- **AC-R8** The stored state contains only the fields in NFR-R1, and records are deleted per
  NFR-R2.

## 7. Defaults chosen in this draft (author to confirm or change)

| Item | Default | Why |
|---|---|---|
| Scheduled time | first call start + 24 h, rounded down to the minute | "Tomorrow" without timezone configuration |
| Return window | 15 min | Room to arrive late; short enough to keep the outcome prompt |
| Choice deadline | 30 min after the first call ends, real time | Time to decide; not affected by the demo clock |
| Presence timeout | 15 s (heartbeat every 5 s) | Survives an ordinary refresh |
| Ring timeout | 45 s | A phone-like ring before giving up |
| Retention | 10 min after the window closes or the call ends | Long enough for a late visitor to see the outcome |

## 8. Open questions (not assumed)

1. Approve the NFR-2 exception in NFR-R1 (metadata-only persistence)?
2. Should a caller be able to return on a different device? That needs a short return code shown
   once, which is a second credential to protect. Not in this draft.
3. Should a caller be able to change a choice before the deadline? Not in this draft.
4. Minimum first-call length before the offer appears (e.g. 60 s)? Not in this draft.
5. The single line: a return call and a new first call can't run at the same time. Is "line busy"
   acceptable for the demo, or should rooms be per call (worker change)?
6. The neutral outcome wording. Proposed: "The other line didn't pick up tonight."
