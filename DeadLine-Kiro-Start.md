# DeadLine — Kiro build brief

Working title only. Name clearance is unresolved. Category: Resurrection.
Prepared October 30, 2026. This brief was prepared in ChatGPT/Codex, not Kiro.
No application implementation has been created in this workspace.

## Paste this first into Kiro

Read this brief and start spec-driven development for the first milestone below. Create requirements, design, and tasks in `.kiro/specs/anonymous-call/`. Ask me to review the requirements before implementation. Record actual Kiro usage honestly. Start by proving the server-mediated audio path and measuring delay; do not substitute a prerecorded redaction effect for working speech detection. Keep secrets out of source control. Use current official provider documentation when choosing SDKs. Do not deploy paid services or run billable calls until credentials and a spending limit have been supplied.

## The experience

Resurrect late-night landline calls and party-line dating as a mobile-first web app. A cohort of 16 men and 16 women in one metro gets to know one another by voice over ten nights. No names, photos, public participant directory, text chat, or social handles before the reveal. Each caller has an assigned nickname. Staff privately assemble cohorts using reciprocal preferences and dealbreakers; calls determine chemistry.

The broader product is a dating experience and an opt-in podcast/live show. Edited calls and paired confessionals build a story. The first one or two finales are live podcast productions in a small recording space. Ticketed stage finales come later. Featured couples first see each other at the reveal, never through a premature in-app photo unlock. Filming and publication require explicit permission.

The vintage telephone is the product interface: ring, lift handset, busy signal, answering machine, hang-up click, dial tone, private notepad. Use warm, restrained operator copy. No swipe interface, modern censor bleeps, or video dates. Generate or record original sounds. Offer visual equivalents and sound controls; handset interaction must also work by keyboard and ordinary taps.

## First milestone: one anonymous call

Build a two-browser test for two consenting adult testers. Target stack for evaluation: Next.js/TypeScript client, LiveKit server-mediated audio with a worker, streaming speech recognition with word timestamps, and server-side buffered replacement of detected identifying spans. The worker language and hosting choice should follow the selected SDK's supported path. These are proposed integrations, not configured services.

1. Tester joins using an expiring room credential and assigned nickname.
2. Both testers see the phone ring and can answer or hang up.
3. Neither caller can subscribe to the other's original microphone track. Enforce this server-side, not only in the interface.
4. Worker receives each source track and produces a separate cleaned output for the other participant. Do not mix a caller's own delayed voice back to them.
5. Buffer audio while speech recognition and detection run. Replace flagged sample spans with telephone-band static, including measured padding. Never merely overlay noise on speech.
6. Begin with direct phone numbers, emails, and explicit self-introductions. Add contextual names, employers, and evasion handling after measuring the first pipeline. Do not claim universal anonymity or zero leaks.
7. If processing fails or falls behind the release deadline, hold the affected output and show a reconnecting state. Never fall back to direct audio. The connection must not silently accumulate unlimited delay.
8. Calls end cleanly on hang-up; room permissions and worker resources are revoked or released.

Start with a proposed 2.5-second buffer, but measure end-to-end one-way latency, recognition finalization time, masked-span coverage, false positives, and conversational usability. A 30-second context window cannot undo audio already released. Cross-call clues and contextual identification remain explicit limitations until tested.

No raw-audio recording, transcript logging, or persistence for this milestone. Check SDK debug settings and provider retention rather than assuming they preserve this policy. Keep processing in memory with bounded buffers. Do not implement phone-number intake, identity-document collection, or public recruitment in the technical test.

### Acceptance checks

- Two browsers exchange live speech only through processed tracks.
- A modified client cannot subscribe to the partner's original track using its token.
- Testers hear ordinary speech, with identifying sample spans replaced on direct scripted tests.
- A detector timeout, recognizer failure, worker disconnect, or queue overflow causes a hold, not an audio bypass.
- Microphone permission denial, network loss, and hang-up have usable recovery/end states.
- Tests cover numbers spoken as words, an identifier crossing chunks, recognition revisions, and false positives such as age, height, and dog count.
- Report misses and latency honestly. Do not use scripted results as evidence of production safety.

## Later demo milestones

After the live relay works: polished phone UI; redacted answering-machine message; seeded cohort schedule; private notes and yes/no choices; mutual preference matching; reveal state gated by the event host for featured couples. Any simulated schedule or verification must be plainly labeled. Private-cohort photo/profile unlock requires a mutual match at day ten and reveals only that partner.

Use fictional people and licensed or original assets in demo data. No real participant data in the public repository. Production identity checks, payment processing, reporting operations, media consent, and research are separate launch work.

## Ten-night format

- Nights 1–2: eight ten-minute intros per night, two-minute breaks; each caller meets all sixteen eligible partners across both nights.
- Night 3: mutual yeses advance, capped at five; second-chance calls for those with none, capped at three advances.
- Nights 4–7: thirty-minute second calls.
- Nights 8–9: forty-five-minute calls with top two or three.
- Night 10: voluntary final rankings, mutual-only matching, and reveal.

Scheduling must respect both participants' availability and avoid double bookings. Handle asymmetric mutual-choice counts explicitly. Stable matching uses incomplete preference lists and allows unmatched people; no pairing without reciprocal acceptance. Define proposal-side treatment and tie handling before choosing an implementation.

## Decisions from this conversation

- Keep participation private; repeat friendly requests for discretion. No posts announcing participation, identifying callers, or sharing calls before the authorized reveal.
- Public posts and reports may be reviewed by staff. Never access private accounts. Confirm violations with human review before removal.
- Jason wants confirmed prohibited posting to mean removal with no refund. Treat this as a policy to be drafted and reviewed before paid recruitment, not an implemented payment guarantee.
- Organize cohorts privately by location, age, reciprocal dating preferences, interests, relationship goals, and lifestyle. Income information, if used, should be optional and distinguish earnings from financial expectations. No salary or profile browsing during calls.
- Proposed return policy, not yet explicitly finalized: six months between participation, twelve months between featured appearances, reunions exempt.
- $100–$150 participant entry is an unvalidated price hypothesis. The original pilot proposed a refundable attendance deposit. Resolve the pilot offer before collecting money.
- Casting for an on-air cohort must not secretly influence private matching outcomes. Audience preferences and clip scores never decide matches.
- Allow withdrawal from filming/stage participation; define how recorded material, safety reports, and deletion requests are handled before launch.

## Kiro evidence and submission

Build with Kiro during the competition window. Preserve specs, steering, useful hooks, and development history in the root `.kiro` directory. A directory alone does not demonstrate meaningful Kiro use. Use a hook for detector regression tests only after implementing a real test command. Explain what Kiro changed or caught with actual examples.

Provided rules set the build window as October 30, 2026, 9 a.m. Pacific through December 4, 2026, 2 p.m. Pacific (11 a.m. and 4 p.m. Central respectively). Disclose the October 27 concept document as prior planning; do not represent earlier work as created during the window. Confirm organizer interpretation if eligibility is uncertain.

Submission needs a functional URL, public GitHub source with an appropriate open-source license, root `.kiro` files, judge access instructions, a public YouTube demo under three minutes, and a factual Kiro-use write-up. Keep judge access working through January 29, 2027. Kiro credits expire December 31 and do not pay third-party hosting/audio charges.

Potential bonuses: student Resurrection (all team members must qualify), startup (founder details and website required), demo, blog, and social post. Crew requires actual Crew work and the specified submission evidence; do not add it solely as a claim. No automatic social publishing.

## Immediate order of work

1. Review requirements in Kiro.
2. Select and verify current SDK/provider capabilities, retention settings, and expected costs.
3. Create a fresh project, record provenance, and choose a license.
4. Prove server-side track isolation and failure hold.
5. Add and test buffered redaction.
6. Test natural conversation with four consenting adults in rotating pairs.
7. Decide whether latency and masking support the product before expanding scope.
