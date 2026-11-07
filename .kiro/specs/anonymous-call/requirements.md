# Anonymous Call — Requirements (Milestone 1)

> Source brief: `DeadLine-Kiro-Start.md` (first milestone: one anonymous call).
> This is a technical test for two consenting adult testers in two browsers — not a production product.
> Requirements approved with refinements; see §7 for approved decisions and §8 for implementation order.

## 1. Purpose

Prove a single two-person anonymous phone call where the **only** audio either caller can hear is server-filtered. The immediate goal is to prove the server-mediated audio path and measure delay, then layer buffered redaction of identifying speech on top of working speech detection.

This is deliberately a feasibility measurement milestone: start by proving track isolation and a failure hold, then add and test buffered redaction, and finally decide — from honest latency and masking measurements — whether the approach supports the product before expanding scope.

## 2. Scope

**In scope**

- Two browsers exchanging live speech only through worker-processed tracks.
- Server-side enforcement that neither caller can subscribe to the other's original microphone track, surviving a modified caller client.
- A worker that receives each source track and produces a separate cleaned output for the other participant.
- Buffered redaction of direct identifying spans (phone numbers, emails, explicit self-introductions) using streaming speech recognition with word timestamps.
- A processing watermark so only detection-complete spans are released; a failure hold / reconnecting state that never falls back to direct audio.
- Clean teardown on hang-up and usable recovery/end states for denial, network loss, and hang-up.
- Instrumentation to measure latency (each direction, including processing and network), recognition finalization, masked-span coverage, false positives, and conversational usability.

**Out of scope (explicit)**

- Phone-number intake, identity-document collection, and public recruitment in the technical test.
- Raw-audio recording, transcript logging, or any persistence.
- Contextual names, employers, and evasion detection (added only after measuring the first pipeline).
- Cross-call clue detection and contextual identification (an explicit limitation until tested).
- Cohort scheduling, mutual-preference matching, reveal, photo unlock, and payments.
- Polished vintage-phone UI (a later demo milestone) — only a minimal ring/answer/hang-up UI is in scope here, kept warm and natural.

## 3. Functional Requirements

**FR-1 — Join with expiring credential and nickname**
A tester joins using an expiring room credential (short TTL) and an assigned nickname. No names, photos, public participant directory, or social handles are exchanged before a reveal (no reveal exists in this milestone).

**FR-2 — Ring, answer, hang up**
Both testers see the phone ring and can answer or hang up. Handset interaction must also work by keyboard and ordinary taps (visual equivalents and sound controls); it must not be pointer-only. Copy is warm and restrained (operator-style), befitting the vintage-phone foundation.

**FR-3 — Server-side track isolation (security-critical)**
Neither caller can subscribe to the other caller's original microphone track. Enforcement is **token-grant-based and server-side**, not dependent on caller-controlled publisher permissions. The isolation must survive a modified caller client that loosens its own publication permissions: because callers cannot subscribe to source tracks at all (their token forbids it), loosening publication cannot expose raw audio to the other caller. A modified client using a caller's token must be unable to subscribe to the partner's original track across join, initial publication, reconnect, and track replacement — no momentary raw-audio exposure. (The architecture was revised to a two-room split after verifying LiveKit offers no server-enforced per-track subscribe deny a client cannot override; see design §3.)

**FR-4 — Worker relay with per-caller outputs**
A server-side worker receives each source track and produces a separate cleaned output track for the other participant. A caller never hears their own delayed voice mixed back to them.

**FR-5 — Buffered redaction (sample replacement, not overlay)**
Audio is buffered while streaming speech recognition (with word timestamps) and detection run. Flagged identifying spans are replaced **in the sample domain** with telephone-band static, including measured padding. Original speech samples are removed/replaced — noise is never merely overlaid on top of speech. Audio is released only for spans that have completed detection (see FR-9); a holdback timer expiring never releases unprocessed audio.

**FR-6 — Detector scope (initial, honest)**
Begin with direct phone numbers, emails, and explicit self-introductions. Contextual names, employers, and evasion handling are added only after measuring the first pipeline. The system must not claim universal anonymity or zero leaks.

**FR-7 — Failure hold / reconnecting state (security-critical)**
If processing fails or falls behind the release deadline (detector timeout, recognizer failure, worker disconnect, or queue overflow), the affected output is held and a reconnecting state is shown. The connection **never falls back to direct audio**. Delay must not silently accumulate without bound: beyond a max-hold watermark, output stalls with a visible reconnecting indicator and the backlog is not replayed as a growing lag. After recovery, stale buffered audio is discarded and processing resumes from a fresh processing boundary; an unchecked backlog is never flushed to the listener.

**FR-8 — Clean teardown and recovery states**
Calls end cleanly on hang-up; room permissions and worker resources are revoked or released. Microphone-permission denial, network loss, and hang-up each have usable recovery/end states.

**FR-9 — Processing watermark & release gating (security-critical)**
A processing watermark tracks which audio spans have completed detection (STT committed/finalized over the span and the detector has run). Only spans at or below the watermark are releasable; a holdback timer expiring never releases unprocessed spans — the timer is a floor for absorbing late revisions, not a release authority. Interim (non-final) transcript revisions do not advance the watermark: the releasable frontier is driven by committed/final results, so a span that later grows (e.g., a number continuing into the next word) is held until finalized. Residual revision-after-release risk is absorbed by the holdback; any miss is reported honestly.

## 4. Non-Functional Requirements

**NFR-1 — Latency and honest measurement**
Holdback buffer is configurable, starting at a proposed 2.5 seconds. Conversational usability is **measured, not labeled unusable in advance**. Instrument and report actual end-to-end one-way latency **in each direction, including processing and network overhead**, plus recognition finalization time, masked-span coverage, false-positive rate, and conversational usability. Report misses and latency honestly; scripted results are not evidence of production safety.

**NFR-2 — No persistence**
No raw-audio recording, transcript logging, or persistence for this milestone. Processing stays in memory with bounded buffers. SDK debug settings and provider retention defaults are checked rather than assumed; the settings verified are documented.

**NFR-3 — Privacy baseline**
Secrets are kept out of source control. No raw audio or transcripts are stored. Cross-call clues and contextual identification remain explicit limitations until tested.

## 5. Constraints

- **C-1** No paid services or billable calls until credentials and a spending limit are supplied. Self-hosted/open-source options for development where possible. External STT calls stay disabled until credentials and a spending cap are supplied.
- **C-2** Use current official provider documentation when selecting SDKs. Verify current pricing and retention settings before any provider call.
- **C-3** The worker language and hosting choice follow the selected SDK's supported path.
- **C-4** No phone-number intake, identity-document collection, or public recruitment in the technical test. Fictional people and licensed/original assets only.
- **C-5** Start by proving the server-mediated audio path and measuring delay. Do not substitute a prerecorded redaction effect for working speech detection.
- **C-6** A Kiro hook for detector regression tests is created only after a real test command exists.

## 6. Acceptance Criteria

- **AC-1** Two browsers exchange live speech only through processed tracks.
- **AC-2** A modified client cannot subscribe to the partner's original track using its token (across join, publication, reconnect, and track replacement).
- **AC-3** Testers hear ordinary speech, with identifying sample spans replaced on direct scripted tests.
- **AC-4** A detector timeout, recognizer failure, worker disconnect, or queue overflow causes a hold, not an audio bypass.
- **AC-5** Microphone-permission denial, network loss, and hang-up have usable recovery/end states.
- **AC-6** Tests cover numbers spoken as words, an identifier crossing chunks, recognition revisions, and false positives such as age, height, and dog count.
- **AC-7** Misses and latency are reported honestly. Scripted results are not used as evidence of production safety.

## 7. Approved decisions

1. **STT provider** — Deepgram Nova-3 first, behind a swappable STT interface. AssemblyAI benchmarking is deferred until the first pipeline works. Verify current pricing and retention settings before any provider call; external STT calls stay disabled until credentials and a spending cap are supplied.
2. **LiveKit hosting** — self-hosted open-source server for local development (avoids cloud hosting charges). Local audio tests and failure tests proceed now; STT may still be billable and stays disabled until credentials/cap are supplied.
3. **Buffer** — configurable 2.5-second start. Conversational usability is measured, not labeled unusable in advance. Report actual end-to-end latency in each direction, including processing and network overhead.
4. **Track isolation gate** — treated as the first implementation gate. Verified LiveKit offers no server-enforced per-track subscribe deny that a client cannot override (publisher-side permission is caller-controlled; server unsubscribe is not persistent; `ParticipantPermission` is boolean-only). Architecture revised to token-grant-based two-room isolation so security survives a modified caller. If this cannot be enforced, the architecture is revised again before proceeding.

## 8. Implementation order

Implement in small phases, beginning with server-enforced isolation and failure hold. Show the test results before adding redaction. Keep the product experience warm and natural; this technical milestone establishes the foundation.
