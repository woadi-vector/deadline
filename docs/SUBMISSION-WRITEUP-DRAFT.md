# How I used Kiro to build DeadLine (draft for the author to edit)

> **Provenance of this draft:** the author's November 7 draft was written in ChatGPT from Kiro
> build reports. Kiro revised it on November 24 against the repository: every number below was
> checked against the repo or a saved evidence file. The author reviews and edits before
> submitting. DeadLine is a working title; replace it if the public name changes.

## What changed from the November 7 draft (for review; not submission text)

| Nov 7 draft said | Repository shows | Change made |
|---|---|---|
| "We started in spec mode" | Session metadata: `agentMode: "vibe"`, `specPlanEnabled: false`, `autopilot: true`; no spec-task entries | Now "spec-driven development in a Vibe/Autopilot session"; the spec files were written by the agent in chat, not by Kiro's guided Spec workflow |
| Not claiming hooks, steering, or property-based tests | All three exist and ran (`docs/KIRO-USAGE.md`) | Claimed, with evidence and their limits |
| The real-speech listening test is still pending | Six live Deepgram windows, Nov 7–24 (run sheet) | Results added, including failures |
| 18 / 5 / 10 / 6 tests | Redaction 31, email recognition 22, mock adapter 7, diagnostics 3 + 3, properties 14, isolation 10, browser 16, return-call 13 + 13 + 11 | Updated table |
| (nothing on the return call) | Milestone 2 spec and prototype | Added |
| Format: "two weeks, 8–10 p.m. local, 45-minute conversations" | The brief describes **ten nights** with 10-, 30-, and 45-minute calls | **Author to decide** which format the public text uses |

## Submission text

I built DeadLine in Kiro IDE on Windows, in one long Vibe session with Autopilot on. I haven't
compared it with Kiro CLI, Web, or Crew. The idea is to bring back late-night phone dating:
anonymous voice conversations over several nights, with a reveal at the end. The interface feels
like a landline, but the hard part is what happens between the microphones. Each caller should
hear only the operator's filtered output, and identifying details should turn into line static
before the other person hears them.

I bring the product rules and review; Kiro researched the SDKs, wrote the code and tests, ran
them, and worked through the failures. I tested the experience by ear.

### Specs first, written in chat

I asked for spec-driven development, and Kiro wrote requirements, a design, and a task plan in
`.kiro/specs/anonymous-call/`. I approved the requirements with six written refinements before
any code. The session ran in Vibe mode, so this was spec-driven work in chat rather than Kiro's
guided Spec workflow. The first milestone was narrow: two people can join a call; neither can reach
the other's raw microphone; a processing failure holds the line instead of exposing audio. The
second milestone, a private "talk again?" return call, has its own spec in
`.kiro/specs/return-call/`. I settled its open questions in writing before Kiro built it.

### Research that changed the architecture

Kiro found that LiveKit's per-track subscribe permission is controlled by the publisher, so a
modified caller client could undo the restriction we planned to rely on. It redesigned around
two rooms. Callers publish into an ingest room where their signed token forbids subscribing,
and listen in a playout room where they can't publish. The worker bridges the two. Later it
found that the Deepgram plugin needed an agent-job context our worker didn't have, and replaced
it with a direct WebSocket client.

### Testing what the listener receives

Isolation tests run against a local LiveKit server. One caller publishes a 440 Hz tone, the
other 660 Hz, and the received audio is analyzed so each caller hears only the partner. That
covers manual subscribe attempts, reconnects, worker restarts, and a worker that starts after
the callers. That last case caught duplicate readers.

### Steering, a hook, and property-based tests

- **Steering** (`.kiro/steering/`): three files recording rules the build already followed: fail-closed audio, token-grant isolation, no secrets or billable calls without authorization, content-free diagnostics, and honest claims. Kiro loaded them into its context, and the ledger rule kept `docs/KIRO-USAGE.md` current.
- **Hook** (`.kiro/hooks/worker-fast-tests-on-save.json`): on every save of a worker Python file, it runs the fast suites without network access. Its log has 47 firings, all on Kiro's own edits. It caught real breakage mid-edit, and a port collision between concurrent runs.
- **Property-based tests** (Hypothesis): the first run failed 6 of 8 properties and exposed three detector bugs the example tests had missed, one of them a silent leak. A seeded measurement later found a fourth silent escape (context trimmed before detection). I asked for the masking properties to be kept separate from the leak-reporting ones, so a passing report can't hide audio that escaped.

### What real speech showed

Six live listening windows on Deepgram Nova-3, one tester on one machine, fictional details,
about $0.21 in total:
- Speech reached the listener in both directions. The worker holds audio about 2.6–3.5 s.
- Phone numbers and a spoken name were masked.
- **Failures I heard, and what Kiro did:**
  - Every number was masked at first, including my age. Kiro traced it to end-of-speech releasing audio early.
  - An email's first half leaked. Kiro reproduced it offline, and found and fixed a second, silent bug in how emails were spanned.
  - A paused email went through with no detection at all. That one is still unexplained.
- **What's left:** the 2.5 s buffer can't protect an address whose end arrives more than about 2.5 s after its start, and that's now recorded as a leak. Ordinary numbers that Deepgram splits across a pause ("twenty eight") are still masked by mistake.

No result here means the product guarantees anonymity, and a missing leak event doesn't prove
nothing escaped: the worker can only report identifiers it recognized.

### The return call

After a call, each person privately chooses to talk again. Every Yes gets identical instructions,
whatever the other person chose. The line rings once only if both chose Yes and both come back
in the arrival window. A decline and a no-show look exactly the same to the person who returns.
Kiro built it with pure rules and injected clocks (13 unit tests). It also built a browser test in
which both callers return and finish a second call, and another where one returns alone and sees
"Tonight's return window has closed." A demo clock lets judges skip a day; it's flag-gated and
clearly labeled. These ran on a mock recognizer, not real speech.

### Test summary

| Group | Result | Establishes |
|---|---|---|
| Redaction fixtures (simulated transcripts) | 31/31 | Pipeline behavior, not recognition accuracy |
| Email recognition | 22/22 | What the detector flags, including 10 harmless phrases |
| Property-based tests | 14/14 | Invariants across generated inputs; masking separate from leak reporting |
| Mock Deepgram adapter | 7/7 | Protocol, opt-out on every connection, shared budget and time limits |
| Isolation (live local LiveKit) | 10/10 | Permissions, partner-only audio, failure hold, reconnects |
| Browser, milestone 1 (mock) | 16/16 | Mic → line → playback stages in Chrome |
| Return call: unit / browser / demo-off | 13 / 13 / 11 | Privacy of choices, ring rules, token grants identical to the first call |
| Live listening windows | 6 | Real speech with failures, as described above |

### What Kiro found vs. what I caught

- **Kiro found:**
  - the caller-controlled permission model;
  - the plugin context problem;
  - duplicate readers;
  - a timer started at boot;
  - four detector bugs via property tests and a seeded measurement;
  - a mock recognizer that would have relayed unredacted voice with no warning.
- **I caught, by ear or in review:**
  - missing recognition silently falling back to unredacted relay;
  - end-of-speech releasing too much;
  - every number being masked;
  - the email leaks.

Kiro diagnosed and fixed those. Kiro also corrected its own claims more than once: a "ringing"
sound that was text-only, and an explanation for the email miss that the next test didn't support.

### Provenance

A concept document dated October 27, 2026 and the build brief (written in ChatGPT/Codex)
preceded the build. Everything else was built in Kiro during the window. Details are in the
README. Concept planning and some review used ChatGPT.

## Before submitting (checklist; not submission text)

- [ ] Decide the public name (or keep the working title) and the format sentence (ten nights vs. two weeks).
- [ ] Public repo, functional URL, judge access through January 29, 2027, and a demo video under 3 minutes (rules).
- [ ] A two-person test on two devices, then update "What real speech showed".
- [ ] A save-hook firing from the author's own edit, so the hook claim covers more than Kiro's edits.
- [ ] Re-check every number against the final commit.
- [ ] Don't label this document as generated by Kiro alone: it began as a ChatGPT draft.
