---
inclusion: always
---

# DeadLine safety invariants

These rules come from the approved requirements (`.kiro/specs/anonymous-call/requirements.md`)
and decisions made during the build. Treat them as hard constraints. If a task conflicts with
one, stop and ask instead of working around it.

## Audio never fails open
- A processing failure holds audio. Missing, disabled, failed, or exhausted STT must never
  fall back to relaying unredacted audio.
- Unredacted relay exists only behind the explicit local flag `LIVEKIT_LOCAL_TEST_RELAY=1`,
  is off by default, and must show the red "RELAY TEST — audio is unredacted" banner.
- After a hold, discard the unchecked backlog and resume from a fresh boundary. Never flush
  unchecked audio to a listener.
- Release only audio the provider has confirmed as processed. A timer expiring is never a
  reason to release unchecked audio.

## Isolation is enforced by token grants
- Callers: ingest `canPublish=true, canSubscribe=false`; playout `canPublish=false,
  canSubscribe=true, canPublishData=false`. Don't loosen these, and don't rely on
  caller-controlled publisher permissions for security.
- A caller never hears their own reflected audio.

## Secrets and spending
- Never print, log, or commit secrets (LiveKit secret, Deepgram key). Read them from gitignored
  env files; report presence as true/false only.
- No billable provider calls (Deepgram or others) without the user's explicit authorization for
  that specific test. Verify against local mocks first (`tests/mock_deepgram.py`).
- Never reset or edit `worker/.usage_state.json`; it is the persisted aggregate budget.
- Deepgram has no enforceable hard spend cap. Don't claim one exists.

## Honesty in claims
- Don't describe any test as guaranteeing anonymity or zero leaks.
- Label simulated or mock results as such. A "Connected" label or an incoming track is not
  proof of audible playback.
