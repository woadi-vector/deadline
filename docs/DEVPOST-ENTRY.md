# DeadLine: Devpost entry (draft for the author to edit)

Category: **Resurrection**. Rewrite anything that doesn't sound like you. DeadLine is still a working title.

## Project name

DeadLine

## Elevator pitch (under 200 characters; pick one)

**A (recommended)**
> You say your phone number. Your date hears static. A late-night dating line, back from the dead, that holds each voice about 3 seconds to buzz out numbers, emails and names.

**B**
> You pick up the handset and talk to a stranger. The server holds your voice about 3 seconds, so the number you shouldn't have shared can turn into line static.

**C**
> Two callers, no photos, no names. Neither can reach the other's raw microphone, even with a modified client. They hear only what the operator lets through.

## About the project

### Inspiration

Late-night phone lines let people meet by voice, before a photo or a profile decided anything. I wanted that back. The catch is that one sentence ("call me at...") ends the anonymity, so the old party line needs a new kind of operator.

### What it does

You choose a nickname and pick up the handset. When the other caller picks up, you talk. What each of you hears has passed through a server-side operator that holds the speech for about 3 seconds and replaces phone numbers, email addresses and self-introduced names with telephone static.

If the operator fails or falls behind, the line holds. It never falls back to your raw voice.

After you hang up, each caller privately chooses whether to talk again. If both say yes and both come back at the scheduled time, the line rings once. A "no" and a no-show look exactly the same to the person waiting.

This is a working prototype for consenting adult testers, not a finished dating service. Redaction can miss things, and voice and conversation can still identify people. The multi-night format and the reveal are not built yet.

### How I built it

I built DeadLine in Kiro IDE on Windows, mainly in a Vibe session with Autopilot on. I set the product rules and reviewed; Kiro researched the SDKs, wrote the code and tests, ran them and worked through the failures. I tested by ear.

- A Next.js client and a Python worker, connected by a self-hosted LiveKit server.
- **Two rooms, not one.** Callers publish into an ingest room where their signed token forbids subscribing. They listen in a playout room where they can't publish. The worker is the only bridge.
- Deepgram Nova-3 streaming recognition with word timestamps, with model-improvement opt-out on every connection.
- A bounded buffer: detect, then replace the flagged samples with static. Never lay noise over speech.
- No audio, transcripts or detector output stored.

### Challenges

- **The first isolation design was wrong.** Kiro found that LiveKit's per-track subscribe permission is controlled by the publisher, so a modified client could undo it. We moved to the two-room token design.
- **End of speech released audio too early.** Every number was masked, including my age. Kiro traced it to a shortcut that skipped the hold.
- **Real speech is not test speech.** The first half of an email got through. Kiro reproduced it offline and found a second, silent bug in the same code.
- **One miss is still unexplained.** A paused email passed with no detection at all.

### Accomplishments

- Isolation tests against a live local LiveKit server: **10/10**, including manual subscribe attempts, reconnects and worker restarts.
- **Six live listening tests** on real recognition (one tester, one machine, scripted fictional details). Phone numbers and a spoken name were masked. Emails were masked when spoken without a pause.
- Property-based tests found bugs that every example test had missed, including a phone number that was never flagged.
- A return call where a decline and a no-show are indistinguishable.

### What I learned

A passing test suite and a working phone call are different things. A missing "leak" event doesn't prove nothing escaped: the operator can only report what it recognized. A 2.5-second buffer can't protect an identifier that takes longer than that to finish.

### What's next

A test with two people on two devices, better handling of paused identifiers, fewer false masks on ordinary numbers, and then the multi-night format with its reveal.

## Built With

`kiro` · `livekit` · `deepgram` · `next.js` · `react` · `typescript` · `python` · `numpy` · `hypothesis`

## How I used Kiro

**Specs.** I asked for spec-driven development. Kiro wrote requirements, design and tasks in `.kiro/specs/anonymous-call/`, and I approved the requirements with six written refinements before any code. The return call got its own spec in `.kiro/specs/return-call/`, and I settled its open questions before Kiro built it. This was spec-driven work in a Vibe chat session, not Kiro's guided Spec workflow.

**Steering.** Three files in `.kiro/steering/` record the rules the build lives by: fail closed, isolate by token grant, no secrets or billable calls without authorization, content-free diagnostics, honest claims. One of them makes Kiro keep its own usage ledger (`docs/KIRO-USAGE.md`).

**Hook.** Every save of a worker Python file runs the fast tests, with Deepgram credentials stripped so it can't make a billable call. The log shows 47 firings on Kiro's own edits: 32 passed and 15 failed, catching half-finished edits and a port collision between concurrent runs.

**Property-based tests.** I asked for them; Kiro wrote them with Hypothesis. The first run failed 6 of 8 properties and exposed three detector bugs, one a silent leak. A seeded measurement Kiro ran later found a fourth. I asked for masking properties to be separated from leak-reporting ones, so a passing report can't hide audio that escaped.

**Where Kiro surprised me.** It found that the permission model we planned on could be undone by the caller, that a mock recognizer would have relayed unredacted voice with no warning, and it corrected its own claims: a "ringing" sound that was only text, and an explanation for the email miss that the next test didn't support.

**What I caught.** Missing recognition silently falling back to unredacted relay, end of speech releasing too much, the over-masked numbers and the email leaks. Kiro diagnosed and fixed those, apart from the unexplained miss.

**Not used.** Crew, custom agents, MCP, powers, CLI or Web.

**Outside Kiro.** An October 27 concept document and the build brief (written in ChatGPT/Codex) came before the build. Concept planning and some review used ChatGPT. Everything else was built in Kiro during the submission period.

## Test summary (optional, for the description or README)

| Group | Result | Scope |
|---|---|---|
| Redaction fixtures | 31/31 | Simulated transcripts |
| Email recognition | 22/22 | Detector only, includes harmless phrases |
| Property-based tests | 14/14 | Simulated recognition |
| Mock Deepgram adapter | 7/7 | Mock |
| Isolation | 10/10 | Live local LiveKit |
| Return call: unit / browser / demo-off | 13 / 13 / 11 | Mock recognizer |
| Live listening tests | 6 runs | Real recognition, failures included |

## Demo video, thumbnail and titles

See [DESIGN-PACK.md](DESIGN-PACK.md).
